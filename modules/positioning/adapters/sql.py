"""定位的 SQLAlchemy 真機 adapter（T08C）。實作 positioning ports：
ProfileProvider（讀 site active position_profile）＋位置估算落庫（寫 position_estimates）＋
is_latest 單一交易切換（翻舊 false＋設新 true，每 asset advisory lock 序列化）＋讀最新。

在「已由 apps/api-host/db.request_context 注入情境（SET LOCAL ROLE app_api + app.*）」的連線上執行。
承重鐵則（對齊 0011 schema、承接 T04/T08A/B）：
- installation_id/tenant_id 一律取 app.current_installation()/app.current_tenant()，不取 body。
- position_estimates.site_id NN＝由 asset（assets.site_id）於 RLS 內解析；跨租戶/不在情境→無 site→拒。
- 跨月全域每 asset 單一 is_latest：T08A 子分割部分唯一僅兜底同月；本層以『單一交易＋每 asset
  pg_advisory_xact_lock』達跨月全域唯一（翻舊所有 is_latest=false→插入新 is_latest=false→設新 is_latest=true）。
- estimated_at 路由至對應月分割；source_observation_ids 已於 domain 驗為 UUID 清單（≥1）。
DB 完整性錯誤轉領域例外：23505（同月第二 latest 兜底）→IsLatestConflict、23503/23514→ValidationError。
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DataError, IntegrityError

from ..domain import PositionEstimate, ValidationError, is_uuid

_COLS = ("id, asset_id, estimated_at, source_type, latitude, longitude, accuracy_m, floor_id, "
         "local_x, local_y, local_z, zone_id, quality_score, quality_band, simulated, explanation, "
         "source_observation_ids, profile_id, profile_version")


class IsLatestConflict(Exception):
    """同 asset 同月已有 is_latest（子分割部分唯一兜底命中）＝並發切換衝突。"""


def _pgcode(exc: Exception) -> str:
    orig = getattr(exc, "orig", None)
    return getattr(orig, "pgcode", "") or ""


class SqlPositionStore:
    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    # ── ProfileProvider：讀 site active position_profile（RLS 內）──
    def active_profile(self, site_id: str) -> Optional[Dict[str, Any]]:
        row = self._conn.execute(
            text("SELECT id, version, parameters FROM position_profiles "
                 "WHERE site_id = CAST(:s AS uuid) AND status = 'active'"),
            {"s": site_id},
        ).first()
        if row is None:
            return None
        return {"id": str(row[0]), "version": int(row[1]), "parameters": row[2] or {}}

    def site_in_scope(self, site_id: str) -> bool:
        # site 是否在當前 RLS 情境（租戶＋site scope）內；否→route 回 403（契約 Forbidden）。
        row = self._conn.execute(
            text("SELECT 1 FROM sites WHERE id = CAST(:s AS uuid) "
                 "AND (app.current_site_ids() IS NULL OR id = ANY(app.current_site_ids()))"),
            {"s": site_id},
        ).first()
        return row is not None

    def _asset_site_id(self, asset_id: str) -> Optional[str]:
        row = self._conn.execute(
            text("SELECT site_id FROM assets WHERE id = CAST(:a AS uuid)"),
            {"a": asset_id},
        ).first()
        return str(row[0]) if row is not None and row[0] is not None else None

    # ── 落庫＋is_latest 單一交易切換（每 asset advisory lock 序列化）──
    def persist_estimate_and_promote(self, est: PositionEstimate) -> str:
        """單一交易內：鎖 asset→插入估算(is_latest=false)→翻舊 false→設新 true。回落地 estimate id。

        呼叫端須在 db.request_context 的交易內執行（本方法不自開交易）。site_id 由 asset 解析（RLS）。
        """
        if not is_uuid(est.asset_id):
            raise ValidationError("asset_id 必須是 UUID")
        site_id = self._asset_site_id(est.asset_id)
        if site_id is None:
            raise ValidationError("asset 不在當前情境或無 site（無法落庫）: %s" % est.asset_id)
        # 每 asset 序列化（跨月全域單一 is_latest 之鎖；交易結束自動釋放）。
        # 鎖鍵以正規化 UUID 文字（CAST→uuid 消除大小寫/格式差異），與下方 INSERT/WHERE 的 CAST 一致；
        # 否則同一 UUID 的不同合法文字形式會算出不同 hashtext→不同鎖→跨月單一 is_latest 失效（Codex R3 Major）。
        self._conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(CAST(:a AS uuid)::text))"), {"a": est.asset_id})
        # source_observation_ids：domain 已驗 UUID 清單；組 uuid[] 字面值（元素皆已驗 UUID）。
        for oid in est.source_observation_ids:
            if not is_uuid(oid):
                raise ValidationError("source_observation_ids 含非 UUID")
        ids_arr = "ARRAY[%s]::uuid[]" % ",".join("'%s'" % o for o in est.source_observation_ids)
        params: Dict[str, Any] = {
            "id": est.id, "site": site_id, "asset": est.asset_id, "eat": est.estimated_at,
            "src": est.source_type, "lat": est.latitude, "lon": est.longitude, "acc": est.accuracy_m,
            "floor": est.floor_id, "lx": est.local_x, "ly": est.local_y, "lz": est.local_z,
            "zone": est.zone_id, "qs": est.quality_score, "qb": est.quality_band,
            "expl": json.dumps(est.explanation, ensure_ascii=False), "sim": est.simulated,
            "pid": est.profile_id, "pver": est.profile_version,
        }
        try:
            self._conn.execute(
                text(
                    "INSERT INTO position_estimates "
                    "(installation_id, tenant_id, site_id, asset_id, estimated_at, source_type, "
                    " source_observation_ids, profile_id, profile_version, latitude, longitude, accuracy_m, "
                    " floor_id, local_x, local_y, local_z, zone_id, quality_score, quality_band, explanation, "
                    " simulated, is_latest, id) "
                    "VALUES (app.current_installation(), app.current_tenant(), CAST(:site AS uuid), "
                    " CAST(:asset AS uuid), CAST(:eat AS timestamptz), :src, " + ids_arr + ", "
                    " CAST(:pid AS uuid), :pver, :lat, :lon, :acc, CAST(:floor AS uuid), :lx, :ly, :lz, "
                    " CAST(:zone AS uuid), :qs, :qb, CAST(:expl AS jsonb), :sim, false, CAST(:id AS uuid))"
                ),
                params,
            )
            # 翻舊：該 asset 其餘 is_latest→false（跨分割；在鎖內故無並發）。
            self._conn.execute(
                text("UPDATE position_estimates SET is_latest = false "
                     "WHERE asset_id = CAST(:a AS uuid) AND is_latest = true AND id <> CAST(:id AS uuid)"),
                {"a": est.asset_id, "id": est.id},
            )
            # 設新：本筆 is_latest→true。
            self._conn.execute(
                text("UPDATE position_estimates SET is_latest = true "
                     "WHERE id = CAST(:id AS uuid) AND estimated_at = CAST(:eat AS timestamptz)"),
                {"id": est.id, "eat": est.estimated_at},
            )
        except IntegrityError as exc:
            code = _pgcode(exc)
            if code == "23505":
                raise IsLatestConflict("is_latest 子分割唯一兜底命中（並發切換）") from exc
            if code in ("23503", "23514", "23502"):
                raise ValidationError("資料違反資料庫約束 (%s)" % code) from exc
            raise
        except DataError as exc:
            raise ValidationError("資料格式不符 (%s)" % _pgcode(exc)) from exc
        return est.id

    # ── 讀最新（契約 /v1/positions/latest）──
    def latest_positions(self, site_id: str, updated_after: Optional[str], include_simulated: bool
                         ) -> List[Dict[str, Any]]:
        clauses = ["is_latest = true", "site_id = CAST(:s AS uuid)"]
        params: Dict[str, Any] = {"s": site_id}
        if not include_simulated:
            clauses.append("simulated = false")
        if updated_after:
            clauses.append("estimated_at > CAST(:ua AS timestamptz)")
            params["ua"] = updated_after
        rows = self._conn.execute(
            text("SELECT " + _COLS + " FROM position_estimates WHERE " + " AND ".join(clauses) +
                 " ORDER BY estimated_at DESC"),
            params,
        ).fetchall()
        return [_row_to_estimate(r) for r in rows]


def _row_to_estimate(r) -> Dict[str, Any]:
    # 對齊契約 PositionEstimate；可空欄位為 None。
    def f(v):
        return float(v) if v is not None else None
    out: Dict[str, Any] = {
        "id": str(r[0]), "asset_id": str(r[1]),
        "estimated_at": r[2].isoformat() if r[2] is not None else None,
        "source_type": r[3],
        "latitude": f(r[4]), "longitude": f(r[5]), "accuracy_m": f(r[6]),
        "floor_id": str(r[7]) if r[7] is not None else None,
        "local_x": f(r[8]), "local_y": f(r[9]), "local_z": f(r[10]),
        "zone_id": str(r[11]) if r[11] is not None else None,
        "quality_score": f(r[12]), "quality_band": r[13], "simulated": bool(r[14]),
        "explanation": r[15] if r[15] is not None else {},
    }
    return out
