"""safety 圍籬/久待規則切片（PLATFORM-GEOFENCE-DWELL-EVENTS，純 Python 狀態機）。

純標準庫、確定性：相同（狀態＋觀測 zone＋時間＋門檻）必得相同（事件集＋新狀態）。供 application/adapter 與單元測試共用。
幾何命中（point-in-polygon）不在此（屬 DB PostGIS，走 adapter.zone_containing）；本模組只收「目前觀測到的 zone_id」做時間/狀態判定。

狀態機（去抖動 + 久待）：
- candidate：目前觀測到的 zone（可能與 confirmed 不同，去抖動中）。observed 變動即重置 candidate_since。
- confirmed：已確認所在 zone（NULL＝確認在所有圍籬外）。
- 進入確認：candidate(非 None) 與 confirmed 不同且持續 ≥ entry_dwell_sec → 先對舊 confirmed 發 geofence_exit（若有）、再對新 zone 發 geofence_enter，confirmed 更新、dwell_emitted 歸零。
- 離開確認：candidate 為 None（在所有圍籬外）且持續 ≥ exit_dwell_sec 且原本有 confirmed → 發 geofence_exit，confirmed 清空。
- 久待：穩定處於 confirmed（candidate==confirmed、非 None）且 now − confirmed_since ≥ stay_too_long_sec 且本次停留尚未發過 → 發 dwell，dwell_emitted 置真（避免重複）。stay_too_long_sec 為 None 時不產 dwell。

門檻來源（控制中樞 D3）：entry/exit_dwell_sec 與幾何來自 zones(0013)；stay_too_long_sec 為 safety_rule_profiles 規則參數（zones 無久待欄、不寫死）。domain 一律以參數收入、不自行讀表。
去敏（intent 紅線）：事件只攜 subject_ref(=asset_id)＋zone_id＋時間，不含原始座標。
"""
from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

GEOFENCE_EVENT_TYPES = ("geofence_enter", "geofence_exit", "dwell")


class ValidationError(Exception):
    """輸入結構/值不合法。"""


def _is_uuid(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


@dataclass(frozen=True)
class GeofenceParams:
    """本次決策的圍籬門檻（由呼叫端每 tick 依情境提供）：
    - entry_dwell_sec：候選（欲進入）zone 的進入去抖動（來自該 zone 的 zones.entry_dwell_sec）。
    - exit_dwell_sec：已確認（欲離開）zone 的離開去抖動（來自該 zone 的 zones.exit_dwell_sec）。
    - stay_too_long_sec：久待門檻（safety_rule_profiles 規則參數；None＝不產 dwell）。
    直接 zone→zone 移轉之確認需同時滿足兩去抖動（取 max），避免只等 entry 就誤發舊 zone exit。"""
    entry_dwell_sec: float = 5.0
    exit_dwell_sec: float = 10.0
    stay_too_long_sec: Optional[float] = None

    def __post_init__(self) -> None:
        for name in ("entry_dwell_sec", "exit_dwell_sec"):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
                raise ValidationError("%s 須為 >=0 有限數值" % name)
        s = self.stay_too_long_sec
        if s is not None and (isinstance(s, bool) or not isinstance(s, (int, float))
                              or not math.isfinite(s) or s <= 0):
            raise ValidationError("stay_too_long_sec 須為 >0 有限數值或 None")


@dataclass(frozen=True)
class GeofenceState:
    """每 asset 的圍籬狀態機快照（對應 geofence_zone_state 列）。"""
    confirmed_zone_id: Optional[str] = None
    confirmed_since: Optional[datetime] = None
    candidate_zone_id: Optional[str] = None
    candidate_since: Optional[datetime] = None
    dwell_emitted: bool = False


def _elapsed(now: datetime, since: Optional[datetime]) -> float:
    return (now - since).total_seconds() if since is not None else 0.0


def evaluate_geofence(state: GeofenceState, observed_zone_id: Optional[str], now: datetime,
                      params: GeofenceParams) -> Tuple[List[Dict[str, Any]], GeofenceState]:
    """套用一次觀測，回 (事件決策清單, 新狀態)。純函式、確定性。

    事件決策＝{"event_type": geofence_enter|geofence_exit|dwell, "zone_id": <uuid>}；呼叫端補 subject_ref/時間。
    """
    if observed_zone_id is not None and not _is_uuid(observed_zone_id):
        raise ValidationError("observed_zone_id 須為 UUID 或 None")
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValidationError("now 須為帶時區的 datetime")
    if not isinstance(params, GeofenceParams):
        raise ValidationError("params 須為 GeofenceParams")
    # 拒倒退時間（亂序定位）：now 不得早於既有狀態時刻，否則去抖動計時與 dwell 會被扭曲。fail-closed。
    for since in (state.candidate_since, state.confirmed_since):
        if since is not None and now < since:
            raise ValidationError("now 早於既有狀態時刻（亂序定位不受理）")

    events: List[Dict[str, Any]] = []

    # 1) 觀測變動→重置候選去抖動計時。
    if observed_zone_id != state.candidate_zone_id:
        state = replace(state, candidate_zone_id=observed_zone_id, candidate_since=now)

    cand_elapsed = _elapsed(now, state.candidate_since)

    if state.candidate_zone_id != state.confirmed_zone_id:
        # 2) 轉移（去抖動）。
        if state.candidate_zone_id is not None:
            # 進入/移轉新 zone：需候選穩定足夠久。直接 zone→zone 需同時滿足新 zone 進入與舊 zone 離開去抖動（取 max），
            # 避免「只等 entry 就誤發舊 zone 的 exit」（Codex Major）。由 None 進入時無舊 zone、只需 entry。
            threshold = params.entry_dwell_sec
            if state.confirmed_zone_id is not None:
                threshold = max(params.entry_dwell_sec, params.exit_dwell_sec)
            if cand_elapsed >= threshold:
                if state.confirmed_zone_id is not None:
                    events.append({"event_type": "geofence_exit", "zone_id": state.confirmed_zone_id})
                events.append({"event_type": "geofence_enter", "zone_id": state.candidate_zone_id})
                state = replace(state, confirmed_zone_id=state.candidate_zone_id,
                                confirmed_since=now, dwell_emitted=False)
        else:
            # 離開至圍籬外：需在外持續 exit_dwell 才確認離開。
            if state.confirmed_zone_id is not None and cand_elapsed >= params.exit_dwell_sec:
                events.append({"event_type": "geofence_exit", "zone_id": state.confirmed_zone_id})
                state = replace(state, confirmed_zone_id=None, confirmed_since=None, dwell_emitted=False)
    else:
        # 3) 穩定於 confirmed → 久待判定。
        if (state.confirmed_zone_id is not None and params.stay_too_long_sec is not None
                and not state.dwell_emitted
                and _elapsed(now, state.confirmed_since) >= params.stay_too_long_sec):
            events.append({"event_type": "dwell", "zone_id": state.confirmed_zone_id})
            state = replace(state, dwell_emitted=True)

    return events, state
