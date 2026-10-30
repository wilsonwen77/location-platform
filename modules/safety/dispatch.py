"""safety 人員(照服員)調度事件純偵測（PLATFORM-DISPATCH-EVENTS，緊急勞動力調度、非常態監控）。

純標準庫、確定性。由上游調度（操作/系統）輸入人員 asset 的調度狀態（available/assigned/off_site）；本模組偵測
「狀態轉移」並發對應事件（進入該狀態時發一次）。幾何/座標不在此（去敏：事件只帶 subject/floor/zone/時間）。

狀態→事件（進入即發、同狀態不重發）：
  available → dispatch_available｜assigned → dispatch_assigned｜off_site → off_site
用途語意：僅「緊急調度安全優先」（dispatch_safety）；非常態勞動監控（intent 紅線）。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

# 調度狀態（對齊 migration 0024 dispatch_personnel_state CHECK）。
DISPATCH_STATUSES = ("available", "assigned", "off_site")
# 調度狀態 → 事件類型（對齊 safety EVENT_TYPES／0024 event_type）。
_STATUS_EVENT = {
    "available": "dispatch_available",
    "assigned": "dispatch_assigned",
    "off_site": "off_site",
}
DISPATCH_EVENT_TYPES = tuple(_STATUS_EVENT.values())
PURPOSE_DISPATCH_SAFETY = "dispatch_safety"


class ValidationError(Exception):
    """輸入結構/值不合法。"""


def evaluate_dispatch(prev_status: Optional[str], new_status: str,
                      now: datetime) -> Tuple[List[Dict[str, Any]], str]:
    """偵測調度狀態轉移。回 (事件決策清單, 正規化後新狀態)。純函式、確定性。

    new_status 須 ∈ DISPATCH_STATUSES；now 須帶時區。new_status != prev_status → 發 1 筆對應事件；相同 → 不發。
    事件決策＝{"event_type": ..., "purpose": "dispatch_safety"}；呼叫端補 subject_ref/floor/zone/時間。
    """
    if new_status not in DISPATCH_STATUSES:
        raise ValidationError("new_status 不在列舉: %r" % (new_status,))
    if prev_status is not None and prev_status not in DISPATCH_STATUSES:
        raise ValidationError("prev_status 不在列舉: %r" % (prev_status,))
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValidationError("now 須為帶時區的 datetime")

    events: List[Dict[str, Any]] = []
    if new_status != prev_status:
        events.append({"event_type": _STATUS_EVENT[new_status], "purpose": PURPOSE_DISPATCH_SAFETY})
    return events, new_status


@dataclass(frozen=True)
class DispatchState:
    """每人員 asset 的調度狀態快照（對應 dispatch_personnel_state 列）。"""
    dispatch_status: Optional[str] = None
    since: Optional[datetime] = None
