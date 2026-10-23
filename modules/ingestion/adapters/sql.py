"""觀測匯入的 SQLAlchemy 真機 adapter（T07C）。實作 ingestion ports：
BatchIdempotencyStore（查既存 payload_sha256）＋BindingResolver（以 observed_at 解析 asset_id），
並提供 device 情境核對與批次落庫（observation_batches＋observations，單交易）。

在「已由 apps/api-host/db.request_context 注入情境（SET LOCAL ROLE app_api + app.*）」的連線上執行。
承重鐵則（對齊 0010 schema、承接 T04/T07A/B）：
- installation_id/tenant_id 一律取 DB 情境函式 app.current_installation()/app.current_tenant()，不取 body。
- tenant 隔離＝0010 FORCE RLS（父表＋分割子表）；observations.site_id NN＝取該 device 的 site_id。
- 冪等＝查 observation_batches(device_id,id) 既存 payload_sha256；application 據此判重放/衝突。
- 綁定解析＝該 device 於 observed_at 當時有效之 primary_tag 綁定對應 asset（RLS 內）；無→NULL、不拒批。
- observed_at 路由至對應月分割（0010 PARTITION BY RANGE）；跨租戶引用→23503（複合 FK）。
DB 完整性錯誤轉領域例外：23505→IdempotencyConflict（unique(device_id,id) 兜底）、23503/23514/23502→ValidationError。
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DataError, IntegrityError

from ..domain import BatchEnvelope, IdempotencyConflict, ValidationError

# observations 可選欄位（INSERT 時以 item.get 取值，缺→NULL）。
_OPTIONAL_COLS = (
    "latitude", "longitude", "altitude_m", "accuracy_m", "floor_id",
    "local_x", "local_y", "local_z", "rssi_dbm", "anchor_or_ap_id",
    "companion_tag_seen_at", "motion_state", "battery_pct",
)


def _pgcode(exc: Exception) -> str:
    orig = getattr(exc, "orig", None)
    return getattr(orig, "pgcode", "") or ""


class SqlObservationStore:
    """同時實作 BatchIdempotencyStore 與 BindingResolver，另含情境核對與落庫。"""

    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    # ── 情境核對：device 是否屬當前 RLS 情境＋site scope；回其 site_id（observations.site_id NN 用）──
    def device_site_id(self, device_id: str) -> Optional[str]:
        # RLS 保證同租戶；再以 app.current_site_ids() 收斂 site scope（site-pinned 情境只允許該站 device；
        # 比照 bindings adapter）。不在租戶/站 scope→None→route 回 403（近似 device bearer 的 device-in-context）。
        row = self._conn.execute(
            text("SELECT site_id FROM devices WHERE id = CAST(:d AS uuid) "
                 "AND (app.current_site_ids() IS NULL OR site_id = ANY(app.current_site_ids()))"),
            {"d": device_id},
        ).first()
        return str(row[0]) if row is not None and row[0] is not None else None

    # ── BatchIdempotencyStore ──
    def get_existing_payload_sha(self, device_id: str, batch_id: str) -> Optional[str]:
        row = self._conn.execute(
            text("SELECT payload_sha256 FROM observation_batches "
                 "WHERE device_id = CAST(:d AS uuid) AND id = CAST(:b AS uuid)"),
            {"d": device_id, "b": batch_id},
        ).first()
        return str(row[0]).strip() if row is not None else None

    # ── BindingResolver ──
    def resolve_asset_id(self, device_id: str, observed_at: str) -> Optional[str]:
        # 該 device 於 observed_at 當時有效之 primary_tag 綁定對應 asset（RLS 內）；無→None。
        row = self._conn.execute(
            text("SELECT asset_id FROM asset_device_bindings "
                 "WHERE device_id = CAST(:d AS uuid) AND binding_role = 'primary_tag' "
                 "AND valid_from <= CAST(:ts AS timestamptz) "
                 "AND (valid_until IS NULL OR valid_until > CAST(:ts AS timestamptz)) "
                 "ORDER BY valid_from DESC LIMIT 1"),
            {"d": device_id, "ts": observed_at},
        ).first()
        return str(row[0]) if row is not None and row[0] is not None else None

    # ── 落庫：observation_batches ＋ observations（單交易；呼叫端 request_context 提供交易）──
    def persist(self, envelope: BatchEnvelope, status: str, item_count: int,
                payload_sha256: str, reject_summary: Dict[str, Any],
                accepted_items: List[Dict[str, Any]], site_id: str) -> None:
        try:
            self._conn.execute(
                text(
                    "INSERT INTO observation_batches "
                    "(installation_id, tenant_id, id, device_id, sent_at, sequence_start, sequence_end, "
                    " item_count, payload_sha256, ingest_status, reject_summary) "
                    "VALUES (app.current_installation(), app.current_tenant(), CAST(:id AS uuid), "
                    " CAST(:dev AS uuid), CAST(:sent AS timestamptz), :ss, :se, :ic, :sha, :status, "
                    " CAST(:reject AS jsonb))"
                ),
                {
                    "id": envelope.batch_id, "dev": envelope.device_id, "sent": envelope.sent_at,
                    "ss": envelope.sequence_start, "se": envelope.sequence_end, "ic": item_count,
                    "sha": payload_sha256, "status": status,
                    "reject": json.dumps(reject_summary, ensure_ascii=False),
                },
            )
            for item in accepted_items:
                params: Dict[str, Any] = {
                    "iid": item["id"], "site": site_id, "bid": envelope.batch_id, "dev": envelope.device_id,
                    "asset": item.get("asset_id"), "seq": item["sequence_no"], "src": item["source_type"],
                    "oat": item["observed_at"], "sim": item["simulated"],
                    "raw": json.dumps(item, ensure_ascii=False),
                }
                for c in _OPTIONAL_COLS:
                    params[c] = item.get(c)
                self._conn.execute(
                    text(
                        "INSERT INTO observations "
                        "(installation_id, tenant_id, site_id, batch_id, device_id, asset_id, sequence_no, "
                        " source_type, observed_at, latitude, longitude, altitude_m, accuracy_m, floor_id, "
                        " local_x, local_y, local_z, rssi_dbm, anchor_or_ap_id, companion_tag_seen_at, "
                        " motion_state, battery_pct, simulated, raw_payload, id) "
                        "VALUES (app.current_installation(), app.current_tenant(), CAST(:site AS uuid), "
                        " CAST(:bid AS uuid), CAST(:dev AS uuid), CAST(:asset AS uuid), :seq, :src, "
                        " CAST(:oat AS timestamptz), :latitude, :longitude, :altitude_m, :accuracy_m, "
                        " CAST(:floor_id AS uuid), :local_x, :local_y, :local_z, :rssi_dbm, :anchor_or_ap_id, "
                        " CAST(:companion_tag_seen_at AS timestamptz), :motion_state, :battery_pct, :sim, "
                        " CAST(:raw AS jsonb), CAST(:iid AS uuid))"
                    ),
                    params,
                )
        except IntegrityError as exc:
            code = _pgcode(exc)
            if code == "23505":
                # 區分 23505 來源（Codex R1 M3：不可一律併為冪等衝突）：
                #   - observation_batches（PK id / unique(device_id,id)）＝並發重複批次 → 冪等衝突（409）。
                #   - observations（unique(observed_at,device_id,sequence_no)）＝重用序號之重複觀測 → 驗證錯（400），非 payload 冪等。
                diag = getattr(getattr(exc, "orig", None), "diag", None)
                cname = (getattr(diag, "constraint_name", "") or "") if diag is not None else ""
                table = (getattr(diag, "table_name", "") or "") if diag is not None else ""
                if "observation_batches" in cname or table == "observation_batches":
                    raise IdempotencyConflict("observation_batches 重複 (device_id,id)＝並發重複批次") from exc
                # 其餘 23505（observations 序號唯一等）→ 重複觀測，屬請求錯。
                raise ValidationError("重複觀測（違反唯一約束 %s）" % (cname or "23505")) from exc
            if code in ("23503", "23514", "23502"):
                raise ValidationError("資料違反資料庫約束 (%s)" % code) from exc
            raise
        except DataError as exc:
            raise ValidationError("資料格式不符 (%s)" % _pgcode(exc)) from exc
