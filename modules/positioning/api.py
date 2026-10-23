"""positioning HTTP 邊界的純輔助（無 fastapi 依賴；供 api-host routes_positions 與測試重用）。

職責：/v1/positions/latest 查詢參數驗證（site_id 必填 UUID、updated_after tz-aware、include_simulated bool）
與回應組裝（{items, server_time}）。對外錯誤碼對齊 Problem.code 樣式（沿 T07C：VALIDATION_FAILED/TENANT_SCOPE_DENIED，
新碼正式納入凍結目錄＝契約 owner 決定，見 T07C R-ERRORCODE-CATALOG 殘留）。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .domain import ValidationError, is_uuid, validate_timestamp

HTTP_VALIDATION_FAILED = "VALIDATION_FAILED"
HTTP_SCOPE_DENIED = "TENANT_SCOPE_DENIED"


def parse_bool(raw: Optional[str], default: bool = False) -> bool:
    if raw is None:            # 查詢參數未提供（absent）→ 預設
        return default
    v = str(raw).strip().lower()
    if v in ("true", "1"):
        return True
    if v in ("false", "0"):
        return False
    # 提供了但為空字串或非法值（如 include_simulated=）→ 400，不靜默當 false（Codex R1 M1）。
    raise ValidationError("include_simulated 須為 boolean（true/false）: %r" % raw)


def validate_latest_query(site_id: Optional[str], updated_after: Optional[str],
                          include_simulated_raw: Optional[str]) -> Tuple[str, Optional[str], bool]:
    """驗 GET /v1/positions/latest 查詢；回 (site_id, updated_after|None, include_simulated)。非法→ValidationError。"""
    if not is_uuid(site_id):
        raise ValidationError("site_id 查詢參數必填且須為 UUID")
    # updated_after：未提供（None）→ 不過濾；提供了（含空字串）→ 必須是合法 tz-aware date-time，否則 400
    # （空字串 updated_after= 會被 validate_timestamp 以『非空字串』拒；Codex R1 M1）。
    if updated_after is None:
        ua: Optional[str] = None
    else:
        validate_timestamp(updated_after)
        ua = updated_after
    inc = parse_bool(include_simulated_raw, default=False)
    return site_id, ua, inc


def latest_response(items: List[Dict[str, Any]], server_time_iso: str) -> Dict[str, Any]:
    return {"items": items, "server_time": server_time_iso}
