"""安全事件的 SQLAlchemy 真機 adapter（PLATFORM-T09B slice 2/3）。實作 safety ports：
device/site 情境判定＋建立一筆 open 安全事件（INSERT safety_events）＋列出/詳情查詢。

在「已由 apps/api-host/db.request_context 注入情境（SET LOCAL ROLE app_api + app.*）」的連線上執行。
承重鐵則（對齊 0005 schema、承接 T09B slice 1 已承重之不變量）：
- installation_id/tenant_id 一律取 app.current_installation()/app.current_tenant()，不取 body。
- 建立 SOS 時只 INSERT safety_events 一列；人工處理另以 domain 狀態機＋列鎖更新事件並寫 append-only 歷史。
- **不寫 sos_transmissions / safety_escalation_steps**，不做任何外部通知。
- DB 完整性錯誤轉領域例外：23505（open-dedupe）→DuplicateOpenEvent（由 application 依 SAFE-SOS-001/002 判冪等重放或 409）；
  23503/23514/23502→ValidationError（→400）；42501（RLS/無情境）→ValidationError（route 已先以 device_in_scope 擋 403）。
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DataError, IntegrityError, ProgrammingError

from modules.authorization.adapters.sql import SqlCapabilityRepository
from modules.authorization.domain import PermissionDenied
from ..api import ContextScopeDenied, DuplicateOpenEvent, EventNotFound, IdempotencyConflict
from ..domain import (
    ActorContext,
    AggregateVersionConflict,
    SafetyEvent,
    ValidationError,
    apply_confirmation,
    apply_transition,
    is_uuid,
    _restore_persisted_event,
)
from ..geofence import GeofenceState
from ..dispatch import DispatchState, PURPOSE_DISPATCH_SAFETY

# 事件之 device 須在當前 site 情境內（RLS 只隔離 tenant；site scope 另以 app.current_site_ids() 限制，
# 否則同租戶跨 site 可互讀——Codex 模組複審 Major#1）。current_site_ids() 為 NULL＝全租戶 site 皆在情境。
_SITE_SCOPE_SQL = ("device_id IN (SELECT id FROM devices WHERE "
                   "app.current_site_ids() IS NULL OR site_id = ANY(app.current_site_ids()))")

_VIEW_COLS = ("id, event_type, trigger_source, severity, status, first_detected_at, "
              "server_received_at, aggregate_version, engineering_score, acknowledged_at, evidence_summary, "
              "asset_id, external_ref, floor_id, zone_id")


def _pgcode(exc: Exception) -> str:
    orig = getattr(exc, "orig", None)
    return getattr(orig, "pgcode", "") or ""


def _iso(v: Any) -> Optional[str]:
    return v.isoformat() if v is not None and hasattr(v, "isoformat") else v


def _row_to_event(r) -> Dict[str, Any]:
    return {
        "id": str(r[0]), "event_type": r[1], "trigger_source": r[2], "severity": r[3], "status": r[4],
        "first_detected_at": _iso(r[5]), "server_received_at": _iso(r[6]),
        "aggregate_version": int(r[7]),
        "engineering_score": (float(r[8]) if r[8] is not None else None),
        "acknowledged_at": _iso(r[9]),
        "evidence_summary": (r[10] if r[10] is not None else {}),
        # 聯盟接通對象欄：subject_ref＝asset_id（既有欄以 subject_ref 曝露）；external_ref 為 opaque 字串原樣回；
        # floor_id/zone_id 轉字串。舊資料（NULL）回 None，向後相容（dependency 面）。
        "subject_ref": (str(r[11]) if r[11] is not None else None),
        "external_ref": r[12],
        "floor_id": (str(r[13]) if r[13] is not None else None),
        "zone_id": (str(r[14]) if r[14] is not None else None),
    }


class SqlSafetyStore:
    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def has_capability(self, principal_id: str, capability_code: str,
                       site_id: Optional[str]) -> bool:
        return SqlCapabilityRepository(self._conn).has_capability(
            principal_id, capability_code, site_id)

    def event_site_id(self, event_id: str) -> Optional[str]:
        if not is_uuid(event_id):
            return None
        row = self._conn.execute(
            text("SELECT d.site_id FROM safety_events e JOIN devices d "
                 "ON d.tenant_id=e.tenant_id AND d.id=e.device_id "
                 "WHERE e.id=CAST(:id AS uuid) "
                 "AND (app.current_site_ids() IS NULL OR d.site_id=ANY(app.current_site_ids()))"),
            {"id": event_id},
        ).first()
        return str(row[0]) if row is not None else None

    def is_confirm_qualified(self, principal_id: str, site_id: str) -> bool:
        """人工分類的第二道門檻；角色 capability 不能取代個人有效資格。"""
        value = self._conn.execute(
            text(
                "SELECT EXISTS (SELECT 1 FROM safety_confirmation_qualifications q "
                "WHERE q.principal_id=CAST(:principal AS uuid) "
                "AND q.principal_id=app.current_user_id() AND q.site_id=CAST(:site AS uuid) "
                "AND q.qualification_code='safety_event_confirmation' AND q.status='active' "
                "AND q.valid_from<=CURRENT_TIMESTAMP "
                "AND (q.valid_until IS NULL OR q.valid_until>CURRENT_TIMESTAMP))"
            ),
            {"principal": principal_id, "site": site_id},
        ).scalar()
        return bool(value)

    def sos_trigger_authorized(self, principal_id: str, device_id: str, trigger_source: str) -> bool:
        """Fail-closed SOS 授權：RBAC＋用途限定的人裝 grant＋來源所需裝置能力。"""
        if not is_uuid(principal_id) or not is_uuid(device_id):
            return False
        required_device_capability = {
            "hardware_button": "input.sos_button",
            "auto_fall": "motion.accelerometer",
        }.get(trigger_source)
        value = self._conn.execute(
            text(
                "SELECT EXISTS ("
                " SELECT 1 FROM devices d"
                " JOIN sos_principal_device_grants g"
                "   ON g.tenant_id = d.tenant_id AND g.device_id = d.id"
                " WHERE d.id = CAST(:device_id AS uuid)"
                "   AND g.principal_id = CAST(:principal_id AS uuid)"
                "   AND g.principal_id = app.current_user_id()"
                "   AND g.status = 'active' AND g.valid_from <= CURRENT_TIMESTAMP"
                "   AND (g.valid_until IS NULL OR g.valid_until > CURRENT_TIMESTAMP)"
                "   AND (app.current_site_ids() IS NULL OR d.site_id = ANY(app.current_site_ids()))"
                "   AND EXISTS ("
                "     SELECT 1 FROM role_assignments ra"
                "     JOIN tenant_roles tr ON tr.tenant_id = ra.tenant_id AND tr.id = ra.role_id"
                "     JOIN role_capability_grants rcg ON rcg.tenant_id = tr.tenant_id AND rcg.role_id = tr.id"
                "     JOIN permission_capabilities pc ON pc.code = rcg.capability_code"
                "     WHERE ra.principal_id = g.principal_id"
                "       AND rcg.capability_code = 'safety.sos.trigger_self'"
                "       AND ra.status = 'active' AND tr.status = 'active' AND pc.status = 'active'"
                "       AND ra.valid_from <= CURRENT_TIMESTAMP"
                "       AND (ra.valid_until IS NULL OR ra.valid_until > CURRENT_TIMESTAMP)"
                "       AND (ra.site_id IS NULL OR ra.site_id = d.site_id)"
                "   )"
                "   AND (CAST(:required_cap AS varchar) IS NULL OR EXISTS ("
                "     SELECT 1 FROM device_capabilities dc"
                "     WHERE dc.tenant_id = d.tenant_id AND dc.device_id = d.id"
                "       AND dc.capability_code = CAST(:required_cap AS varchar)"
                "       AND dc.status = 'verified' AND dc.valid_from <= CURRENT_TIMESTAMP"
                "       AND (dc.valid_to IS NULL OR dc.valid_to > CURRENT_TIMESTAMP)"
                "   ))"
                ")"
            ),
            {"principal_id": principal_id, "device_id": device_id,
             "required_cap": required_device_capability},
        ).scalar()
        return bool(value)

    def device_in_scope(self, device_id: str) -> bool:
        if not is_uuid(device_id):
            return False
        row = self._conn.execute(
            text("SELECT 1 FROM devices WHERE id = CAST(:d AS uuid) "
                 "AND (app.current_site_ids() IS NULL OR site_id = ANY(app.current_site_ids()))"),
            {"d": device_id},
        ).first()
        return row is not None

    def site_in_scope(self, site_id: str) -> bool:
        if not is_uuid(site_id):
            return False
        row = self._conn.execute(
            text("SELECT 1 FROM sites WHERE id = CAST(:s AS uuid) "
                 "AND (app.current_site_ids() IS NULL OR id = ANY(app.current_site_ids()))"),
            {"s": site_id},
        ).first()
        return row is not None

    def asset_in_scope(self, asset_id: str) -> bool:
        """asset 之 site 是否在當前 site 情境內（Codex R2 Major#1：建立事件時 asset 須與 device 同受 site-scope，
        否則同租戶跨 site 資產可被關聯）。current_site_ids() 為 NULL＝全租戶 site 皆在情境。"""
        if not is_uuid(asset_id):
            return False
        row = self._conn.execute(
            text("SELECT 1 FROM assets WHERE id = CAST(:a AS uuid) "
                 "AND (app.current_site_ids() IS NULL OR site_id = ANY(app.current_site_ids()))"),
            {"a": asset_id},
        ).first()
        return row is not None

    def floor_in_scope(self, floor_id: str) -> bool:
        """floor 之 site 是否在當前 site 情境內（比照 asset：建立事件時對象樓層須同受 site-scope）。
        跨租戶 floor 於 RLS 下不可見→查無→False→403，不洩漏存在與否。current_site_ids() 為 NULL＝全租戶 site 皆在情境。"""
        if not is_uuid(floor_id):
            return False
        row = self._conn.execute(
            text("SELECT 1 FROM floors WHERE id = CAST(:f AS uuid) "
                 "AND (app.current_site_ids() IS NULL OR site_id = ANY(app.current_site_ids()))"),
            {"f": floor_id},
        ).first()
        return row is not None

    def zone_in_scope(self, zone_id: str) -> bool:
        """zone 之 site 是否在當前 site 情境內（比照 floor）。跨租戶 zone RLS 下不可見→False→403。"""
        if not is_uuid(zone_id):
            return False
        row = self._conn.execute(
            text("SELECT 1 FROM zones WHERE id = CAST(:z AS uuid) "
                 "AND (app.current_site_ids() IS NULL OR site_id = ANY(app.current_site_ids()))"),
            {"z": zone_id},
        ).first()
        return row is not None

    # ── PLATFORM-GEOFENCE-DWELL-EVENTS：圍籬命中與狀態機持久化 ──────────────────
    def zone_containing(self, site_id: str, floor_id: str,
                        local_x: float, local_y: float) -> Optional[str]:
        """DB PostGIS ST_Contains 命中：同租戶（RLS）＋site-scope＋指定 floor，回優先權最高之 zone_id；無則 None。
        讀 facilities(zones)，不直寫他表。本地座標點 SRID 0（對齊 zones.polygon_local geometry(Polygon,0)）。"""
        if not is_uuid(site_id) or not is_uuid(floor_id):
            return None
        row = self._conn.execute(
            text("SELECT id FROM zones WHERE site_id = CAST(:s AS uuid) AND floor_id = CAST(:f AS uuid) "
                 "AND status = 'active' "  # 僅命中啟用中圍籬（Codex Major：不得命中 inactive）
                 "AND (app.current_site_ids() IS NULL OR site_id = ANY(app.current_site_ids())) "
                 "AND ST_Contains(polygon_local, ST_SetSRID(ST_MakePoint(:x, :y), 0)) "
                 "ORDER BY priority DESC, id ASC LIMIT 1"),
            {"s": site_id, "f": floor_id, "x": float(local_x), "y": float(local_y)},
        ).first()
        return str(row[0]) if row is not None else None

    def zone_dwell_params(self, zone_id: str) -> Optional[Tuple[float, float]]:
        """回 zone 的 (entry_dwell_sec, exit_dwell_sec)（去抖動門檻，來自 zones(0013)）；查無→None。RLS 內。"""
        if not is_uuid(zone_id):
            return None
        row = self._conn.execute(
            text("SELECT entry_dwell_sec, exit_dwell_sec FROM zones WHERE id = CAST(:z AS uuid)"),
            {"z": zone_id},
        ).first()
        return (float(row[0]), float(row[1])) if row is not None else None

    def asset_site_id(self, asset_id: str) -> Optional[str]:
        """回 asset 的 site_id（RLS＋site-scope 內）；查無/不在情境→None。供核對輸入 site 與 asset 實際 site 一致。"""
        if not is_uuid(asset_id):
            return None
        row = self._conn.execute(
            text("SELECT site_id FROM assets WHERE id = CAST(:a AS uuid) "
                 "AND (app.current_site_ids() IS NULL OR site_id = ANY(app.current_site_ids()))"),
            {"a": asset_id},
        ).first()
        return str(row[0]) if row is not None and row[0] is not None else None

    def geofence_stay_too_long_sec(self, site_id: str) -> Optional[float]:
        """久待門檻（safety_rule_profiles 規則參數，D3）：active profile 之 rules#>>'{geofence,stay_too_long_sec}'；
        site-scoped 覆寫 tenant-scoped；查無→None（則不產 dwell）。RLS 內、只讀。"""
        if not is_uuid(site_id):
            return None
        row = self._conn.execute(
            text("SELECT (rules #>> '{geofence,stay_too_long_sec}')::float8 AS v "
                 "FROM safety_rule_profiles "
                 "WHERE status = 'active' AND (rules #>> '{geofence,stay_too_long_sec}') IS NOT NULL "
                 "AND (scope_type = 'tenant' OR (scope_type = 'site' AND scope_id = :site)) "
                 "ORDER BY (scope_type = 'site') DESC, version DESC LIMIT 1"),
            {"site": site_id},
        ).first()
        if row is None or row[0] is None:
            return None
        val = float(row[0])
        return val if val > 0 else None

    def get_geofence_state_for_update(self, asset_id: str) -> Optional["GeofenceState"]:
        """同 get_geofence_state 但序列化並行評估（Codex Major：dwell 一次性）。先取 per-asset advisory xact lock
        （比照 positioning_tick；涵蓋首次無列、FOR UPDATE 鎖不到的 race），再對既有列 FOR UPDATE。鎖隨交易結束釋放。"""
        if not is_uuid(asset_id):
            return None
        self._conn.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended('geofence:' || :a, 0))"),
            {"a": asset_id},
        )
        row = self._conn.execute(
            text("SELECT confirmed_zone_id, confirmed_since, candidate_zone_id, candidate_since, dwell_emitted "
                 "FROM geofence_zone_state WHERE asset_id = CAST(:a AS uuid) FOR UPDATE"),
            {"a": asset_id},
        ).first()
        if row is None:
            return None
        return GeofenceState(
            confirmed_zone_id=(str(row[0]) if row[0] is not None else None),
            confirmed_since=row[1],
            candidate_zone_id=(str(row[2]) if row[2] is not None else None),
            candidate_since=row[3],
            dwell_emitted=bool(row[4]),
        )

    def get_geofence_state(self, asset_id: str) -> Optional[GeofenceState]:
        """載入 asset 圍籬狀態（RLS 內）；無則 None。時刻回 tz-aware datetime。"""
        if not is_uuid(asset_id):
            return None
        row = self._conn.execute(
            text("SELECT confirmed_zone_id, confirmed_since, candidate_zone_id, candidate_since, dwell_emitted "
                 "FROM geofence_zone_state WHERE asset_id = CAST(:a AS uuid)"),
            {"a": asset_id},
        ).first()
        if row is None:
            return None
        return GeofenceState(
            confirmed_zone_id=(str(row[0]) if row[0] is not None else None),
            confirmed_since=row[1],
            candidate_zone_id=(str(row[2]) if row[2] is not None else None),
            candidate_since=row[3],
            dwell_emitted=bool(row[4]),
        )

    def save_geofence_state(self, asset_id: str, state: GeofenceState) -> None:
        """upsert asset 圍籬狀態；installation/tenant 取情境、不採信 body；更新時 aggregate_version 遞增。"""
        if not is_uuid(asset_id):
            raise ValidationError("asset_id 必須是 UUID")
        self._conn.execute(
            text(
                "INSERT INTO geofence_zone_state "
                "(installation_id, tenant_id, asset_id, confirmed_zone_id, confirmed_since, "
                " candidate_zone_id, candidate_since, dwell_emitted) "
                "VALUES (app.current_installation(), app.current_tenant(), CAST(:a AS uuid), "
                " CAST(:cz AS uuid), CAST(:cs AS timestamptz), CAST(:ndz AS uuid), CAST(:nds AS timestamptz), :de) "
                "ON CONFLICT (tenant_id, asset_id) DO UPDATE SET "
                " confirmed_zone_id = EXCLUDED.confirmed_zone_id, confirmed_since = EXCLUDED.confirmed_since, "
                " candidate_zone_id = EXCLUDED.candidate_zone_id, candidate_since = EXCLUDED.candidate_since, "
                " dwell_emitted = EXCLUDED.dwell_emitted, "
                " aggregate_version = geofence_zone_state.aggregate_version + 1, updated_at = now()"
            ),
            {"a": asset_id,
             "cz": state.confirmed_zone_id,
             "cs": state.confirmed_since.isoformat() if state.confirmed_since is not None else None,
             "ndz": state.candidate_zone_id,
             "nds": state.candidate_since.isoformat() if state.candidate_since is not None else None,
             "de": bool(state.dwell_emitted)},
        )

    # ── PLATFORM-DISPATCH-EVENTS：人員調度狀態持久化 ──────────────────────────
    def asset_is_person(self, asset_id: str) -> bool:
        """asset 是否為 person 型且在當前 site 情境內（人員調度僅對 person；跨租戶 RLS 下不可見→False）。"""
        if not is_uuid(asset_id):
            return False
        row = self._conn.execute(
            text("SELECT 1 FROM assets WHERE id = CAST(:a AS uuid) AND asset_type = 'person' "
                 "AND (app.current_site_ids() IS NULL OR site_id = ANY(app.current_site_ids()))"),
            {"a": asset_id},
        ).first()
        return row is not None

    def get_dispatch_state_for_update(self, asset_id: str) -> Optional[DispatchState]:
        """載入人員 asset 調度狀態並序列化並行（per-asset advisory xact lock＋既有列 FOR UPDATE）；無則 None。"""
        if not is_uuid(asset_id):
            return None
        self._conn.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended('dispatch:' || :a, 0))"),
            {"a": asset_id},
        )
        row = self._conn.execute(
            text("SELECT dispatch_status, since FROM dispatch_personnel_state "
                 "WHERE asset_id = CAST(:a AS uuid) FOR UPDATE"),
            {"a": asset_id},
        ).first()
        if row is None:
            return None
        return DispatchState(dispatch_status=row[0], since=row[1])

    def save_dispatch_state(self, asset_id: str, status: str, since) -> None:
        """upsert 人員調度狀態（tenant 取情境、不採信 body；更新時 aggregate_version 遞增；purpose 固定 dispatch_safety）。"""
        if not is_uuid(asset_id):
            raise ValidationError("asset_id 必須是 UUID")
        self._conn.execute(
            text(
                "INSERT INTO dispatch_personnel_state "
                "(installation_id, tenant_id, asset_id, dispatch_status, since, purpose) "
                "VALUES (app.current_installation(), app.current_tenant(), CAST(:a AS uuid), :st, "
                " CAST(:since AS timestamptz), :purpose) "
                "ON CONFLICT (tenant_id, asset_id) DO UPDATE SET "
                " dispatch_status = EXCLUDED.dispatch_status, since = EXCLUDED.since, "
                " aggregate_version = dispatch_personnel_state.aggregate_version + 1, updated_at = now()"
            ),
            {"a": asset_id, "st": status,
             "since": since.isoformat() if hasattr(since, "isoformat") else since,
             "purpose": PURPOSE_DISPATCH_SAFETY},
        )

    def insert_open_event(self, event: SafetyEvent, *, evidence_summary: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """INSERT 一筆 open 事件；租戶欄取 app.current_*()（不採信 body）。回落地列（含 server_received_at）。

        evidence_summary（jsonb）承載本 slice 的 simulated 旗標等（Codex R2 Minor：simulated 不得驗型後靜默丟棄；
        0005 safety_events 無 simulated 欄，故落入既有 evidence_summary jsonb 以保留並於詳情可辨）。
        """
        params: Dict[str, Any] = {
            "id": event.id, "device": event.device_id, "asset": event.asset_id,
            "etype": event.event_type, "trig": event.trigger_source, "sev": event.severity,
            "status": event.status, "dk": event.dedupe_key,
            "fda": event.first_detected_at, "lda": event.last_detected_at,
            "rv": event.rule_version, "escore": event.engineering_score,
            "agg": event.aggregate_version,
            "esum": json.dumps(evidence_summary or {}, ensure_ascii=False),
            # 聯盟接通對象欄（0021）：external_ref opaque 字串；floor/zone 為 UUID（tenant-composite FK 於 DB 防繞）。
            "eref": event.external_ref, "floor": event.floor_id, "zone": event.zone_id,
        }
        row = None
        try:
            # savepoint：23505（open-dedupe）等約束違反只回滾本 INSERT，不中止外層請求交易，
            # 使上層得以在同交易內 find_open_by_dedupe 做 SAFE-SOS-001/002 冪等比對（否則交易中止→500）。
            with self._conn.begin_nested():
                row = self._conn.execute(
                    text(
                        "INSERT INTO safety_events "
                        "(id, installation_id, tenant_id, device_id, asset_id, event_type, trigger_source, "
                        " severity, status, dedupe_key, first_detected_at, last_detected_at, rule_version, "
                        " engineering_score, aggregate_version, evidence_summary, external_ref, floor_id, zone_id) "
                        "VALUES (CAST(:id AS uuid), app.current_installation(), app.current_tenant(), "
                        " CAST(:device AS uuid), CAST(:asset AS uuid), :etype, :trig, :sev, :status, :dk, "
                        " CAST(:fda AS timestamptz), CAST(:lda AS timestamptz), :rv, :escore, :agg, CAST(:esum AS jsonb), "
                        " :eref, CAST(:floor AS uuid), CAST(:zone AS uuid)) "
                        "RETURNING " + _VIEW_COLS
                    ),
                    params,
                ).first()
        except IntegrityError as exc:
            code = _pgcode(exc)
            if code == "23505":
                raise DuplicateOpenEvent(
                    "同 (tenant,event_type,dedupe_key) 已有未結事件（open-dedupe）") from exc
            if code in ("23503", "23514", "23502"):
                raise ValidationError("資料違反資料庫約束 (%s)" % code) from exc
            raise
        except ProgrammingError as exc:
            # 42501 insufficient_privilege（RLS WITH CHECK 拒／無情境）＝psycopg2 ProgrammingError，
            # 非 IntegrityError（Codex 模組複審 Major#2：原僅捕 IntegrityError→漏接→500）。映射 403。
            if _pgcode(exc) == "42501":
                raise ContextScopeDenied("情境/權限不足，無法落庫 (42501)") from exc
            raise
        except DataError as exc:
            raise ValidationError("資料格式不符 (%s)" % _pgcode(exc)) from exc
        return _row_to_event(row)

    def list_events(self, *, site_id: Optional[str], event_type: Optional[str],
                    status: Optional[str], cursor: Optional[Tuple[str, str]],
                    page_size: int) -> List[Dict[str, Any]]:
        """回最多 page_size+1 列（多出的一列供上層判定『還有下一頁』並組游標）。

        site-scope 一律套用（Major#1）；keyset 游標以 (server_received_at, id) 嚴格遞減分頁（穩定、無 OFFSET 漂移）。
        """
        clauses: List[str] = [_SITE_SCOPE_SQL]
        params: Dict[str, Any] = {"lim": max(1, int(page_size)) + 1}
        if event_type is not None:
            clauses.append("event_type = :etype")
            params["etype"] = event_type
        if status is not None:
            clauses.append("status = :status")
            params["status"] = status
        if site_id is not None:
            clauses.append("device_id IN (SELECT id FROM devices WHERE site_id = CAST(:site AS uuid))")
            params["site"] = site_id
        if cursor is not None:
            cts, cid = cursor
            clauses.append("(server_received_at < CAST(:cts AS timestamptz) "
                           "OR (server_received_at = CAST(:cts AS timestamptz) AND id < CAST(:cid AS uuid)))")
            params["cts"] = cts
            params["cid"] = cid
        rows = self._conn.execute(
            text("SELECT " + _VIEW_COLS + " FROM safety_events WHERE " + " AND ".join(clauses) +
                 " ORDER BY server_received_at DESC, id DESC LIMIT :lim"),
            params,
        ).fetchall()
        return [_row_to_event(r) for r in rows]

    def get_event(self, event_id: str) -> Optional[Dict[str, Any]]:
        # site-scope 一律套用（Major#1）：事件之 device 須在當前 site 情境內，否則視為不存在（404、不洩漏）。
        row = self._conn.execute(
            text("SELECT " + _VIEW_COLS + " FROM safety_events WHERE id = CAST(:id AS uuid) AND " + _SITE_SCOPE_SQL),
            {"id": event_id},
        ).first()
        if row is None:
            return None
        event = _row_to_event(row)
        history = self._conn.execute(
            text("SELECT t.from_status,t.to_status,t.actor_type,t.actor_id,t.occurred_at,"
                 "t.reason_code,t.note,t.classification,t.action_code,t.aggregate_version "
                 "FROM safety_event_transitions t JOIN safety_events e "
                 "ON e.tenant_id=t.tenant_id AND e.id=t.event_id "
                 "WHERE t.event_id=CAST(:id AS uuid) AND "
                 "e.device_id IN (SELECT id FROM devices WHERE app.current_site_ids() IS NULL "
                 "OR site_id=ANY(app.current_site_ids())) ORDER BY t.aggregate_version"),
            {"id": event_id},
        ).fetchall()
        event["transitions"] = [{
            "from_status": r[0], "to_status": r[1], "actor_type": r[2],
            "actor_id": str(r[3]) if r[3] is not None else None,
            "occurred_at": _iso(r[4]), "reason_code": r[5], "note": r[6],
            "classification": r[7], "action_code": r[8],
            "aggregate_version": int(r[9]),
        } for r in history]
        return event

    def find_open_by_dedupe(self, event_type: str, dedupe_key: str) -> Optional[Dict[str, Any]]:
        # 同 (event_type, dedupe_key) 之未結事件（open-dedupe 唯一範圍）；供 SOS 冪等比對。RLS＋site-scope 內。
        row = self._conn.execute(
            text("SELECT " + _VIEW_COLS + " FROM safety_events "
                 "WHERE event_type = :et AND dedupe_key = :dk "
                 "AND status IN ('open','acknowledged','in_progress') AND " + _SITE_SCOPE_SQL +
                 " ORDER BY server_received_at DESC LIMIT 1"),
            {"et": event_type, "dk": dedupe_key},
        ).first()
        return _row_to_event(row) if row is not None else None

    def apply_event_action(self, *, event_id: str, action: str, expected_version: int,
                           actor_id: str, reason_code: str, note: str,
                           classification: Optional[str], idempotency_key: str,
                           request_hash: str) -> Dict[str, Any]:
        """原子人工處理：事件列鎖、domain 狀態機、樂觀鎖、冪等收據與 append-only 歷史。"""
        # resolve 是真人安全不可逆終態；HTTP 雖已停用，adapter 也必須 fail-closed，
        # 避免內部呼叫或未來新 route 繞過紅線。
        if action == "resolve":
            raise PermissionDenied("safety.event.resolve.disabled")
        capability = {
            "acknowledge": "safety.event.acknowledge",
            "start_response": "safety.event.start_response",
            "confirm": "safety.event.confirm",
            "resolve": "safety.event.resolve",
        }.get(action)
        if capability is None:
            raise ValidationError("不支援的安全事件動作")
        site_id = self.event_site_id(event_id)
        if site_id is None:
            raise EventNotFound("事件不存在或不在當前情境")
        current_user = self._conn.execute(text("SELECT app.current_user_id()")).scalar()
        if current_user is None or str(current_user) != actor_id:
            raise PermissionDenied(capability)
        if not self.has_capability(actor_id, capability, site_id):
            raise PermissionDenied(capability)
        if action == "confirm" and not self.is_confirm_qualified(actor_id, site_id):
            raise PermissionDenied("safety.event.confirm.qualified")

        params = {"id": event_id, "actor": actor_id, "reason": reason_code, "note": note,
                  "classification": classification, "ikey": idempotency_key,
                  "rhash": request_hash, "expected": expected_version, "action": action}

        def replay_if_present() -> Optional[Dict[str, Any]]:
            row = self._conn.execute(
                text("SELECT t.request_hash,t.response_snapshot FROM safety_event_transitions t "
                     "JOIN safety_events e ON e.tenant_id=t.tenant_id AND e.id=t.event_id "
                     "WHERE t.event_id=CAST(:id AS uuid) AND t.idempotency_key=:ikey "
                     "AND e.device_id IN (SELECT id FROM devices WHERE app.current_site_ids() IS NULL "
                     "OR site_id=ANY(app.current_site_ids()))"), params).first()
            if row is None:
                return None
            if row[0] != request_hash:
                raise IdempotencyConflict("同一 Idempotency-Key 不可送不同內容")
            return dict(row[1])

        replay = replay_if_present()
        if replay is not None:
            return replay

        cols = ("id,device_id,event_type,trigger_source,severity,status,dedupe_key,first_detected_at,"
                "last_detected_at,rule_version,aggregate_version,asset_id,engineering_score,"
                "acknowledged_by,resolution_code,resolution_note,cancel_source,cancel_reason")
        row = self._conn.execute(
            text("SELECT " + cols + " FROM safety_events WHERE id=CAST(:id AS uuid) AND "
                 + _SITE_SCOPE_SQL + " FOR UPDATE"), params).first()
        if row is None:
            raise EventNotFound("事件不存在或不在當前情境")

        # 等待另一交易列鎖後再次查冪等紀錄，避免同 key 競態誤報版本衝突。
        replay = replay_if_present()
        if replay is not None:
            return replay

        names = ("id", "device_id", "event_type", "trigger_source", "severity", "status",
                 "dedupe_key", "first_detected_at", "last_detected_at", "rule_version",
                 "aggregate_version", "asset_id", "engineering_score", "acknowledged_by",
                 "resolution_code", "resolution_note", "cancel_source", "cancel_reason")
        values = dict(zip(names, row))
        for key in ("id", "device_id", "asset_id", "acknowledged_by"):
            if values.get(key) is not None:
                values[key] = str(values[key])
        for key in ("first_detected_at", "last_detected_at"):
            values[key] = _iso(values[key])
        current = _restore_persisted_event(values)
        actor = ActorContext(actor_id=actor_id, actor_kind="human", authorization_verified=True)
        if action == "confirm":
            updated = apply_confirmation(current, classification, expected_version, actor=actor)
        else:
            target = {"acknowledge": "acknowledged", "start_response": "in_progress",
                      "resolve": "resolved"}.get(action)
            if target is None:
                raise ValidationError("不支援的安全事件動作")
            updated = apply_transition(
                current, target, expected_version, actor=actor,
                resolution_code=(reason_code if action == "resolve" else None),
                resolution_note=(note if action == "resolve" else None),
            )

        sets = ["status=:status", "aggregate_version=:new_version"]
        params.update({"status": updated.status, "new_version": updated.aggregate_version})
        if action == "acknowledge":
            sets += ["acknowledged_by=CAST(:actor AS uuid)", "acknowledged_at=CURRENT_TIMESTAMP"]
        if action == "resolve":
            sets += ["resolution_code=:reason", "resolution_note=:note"]
        changed = self._conn.execute(
            text("UPDATE safety_events SET " + ",".join(sets) +
                 " WHERE id=CAST(:id AS uuid) AND aggregate_version=:expected AND " + _SITE_SCOPE_SQL +
                 " RETURNING " + _VIEW_COLS), params).first()
        if changed is None:
            raise AggregateVersionConflict("事件版本已被其他操作更新")
        response = _row_to_event(changed)
        response_json = json.dumps(response, ensure_ascii=False, separators=(",", ":"))
        self._conn.execute(
            text("INSERT INTO safety_event_transitions "
                 "(installation_id,tenant_id,event_id,from_status,to_status,action_code,actor_type,actor_id,"
                 "reason_code,note,classification,idempotency_key,request_hash,aggregate_version,response_snapshot) "
                 "VALUES (app.current_installation(),app.current_tenant(),CAST(:id AS uuid),:from_status,:status,"
                 ":action,'user',CAST(:actor AS uuid),:reason,:note,:classification,:ikey,:rhash,:new_version,"
                 "CAST(:snapshot AS jsonb))"),
            {**params, "from_status": current.status, "snapshot": response_json},
        )
        return response
