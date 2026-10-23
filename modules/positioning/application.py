"""positioning 應用層用例（內部；不對外開 HTTP，端點於 T08C）。

估算流程：
1. 驗證輸入（asset_id/site_id UUID、now tz-aware、觀測集非空、每筆結構）。
2. 取 site 的 active position_profile（ProfileProvider port）；無→NoActiveProfile（缺省拒絕，不以預設硬跑）。
3. build_estimate 算出單一位置估算（勝出來源＋品質分數/band＋explanation＋simulated）。
4. 產出 is_latest 切換計畫（latest_switch_plan；純決策，落庫於 T08C 單一交易＋每 asset 鎖）。

授權與承重：tenant/site 隔離＝T03/T08A FORCE RLS（真機 adapter 在已注入情境連線執行，T08C）。
本層不接受、不讀取任何租戶識別；一切經情境與 RLS。本層無儲存副作用（純判定）。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from .domain import (
    CandidateObservation,
    NoUsableObservation,
    PositionEstimate,
    ValidationError,
    build_estimate,
    is_uuid,
    latest_switch_plan,
    validate_timestamp,
)
from .ports import ProfileProvider


class NoActiveProfile(Exception):
    """site 無 active position_profile＝缺省拒絕（不以預設參數硬跑）。"""


_OBS_ALLOWED = {"id", "source_type", "observed_at", "simulated", "accuracy_m",
                "latitude", "longitude", "floor_id", "local_x", "local_y", "local_z"}
_OBS_REQUIRED = {"id", "source_type", "observed_at"}


def _to_candidate(raw: Any) -> CandidateObservation:
    if not isinstance(raw, dict):
        raise ValidationError("observation 必須是物件")
    extra = set(raw.keys()) - _OBS_ALLOWED
    if extra:
        raise ValidationError("observation 不允許的欄位: %s" % ",".join(sorted(extra)))
    missing = _OBS_REQUIRED - set(raw.keys())
    if missing:
        raise ValidationError("observation 缺必填: %s" % ",".join(sorted(missing)))
    null_keys = sorted(k for k, v in raw.items() if v is None)
    if null_keys:
        raise ValidationError("observation 欄位不接受 null（請省略該鍵）: %s" % ",".join(null_keys))
    sim = raw.get("simulated", False)
    if not isinstance(sim, bool):
        raise ValidationError("simulated 必須是 boolean")
    return CandidateObservation(
        id=raw["id"], source_type=raw["source_type"], observed_at=raw["observed_at"], simulated=sim,
        accuracy_m=raw.get("accuracy_m"), latitude=raw.get("latitude"), longitude=raw.get("longitude"),
        floor_id=raw.get("floor_id"), local_x=raw.get("local_x"), local_y=raw.get("local_y"), local_z=raw.get("local_z"),
    )


@dataclass(frozen=True)
class EstimateResult:
    estimate: PositionEstimate
    switch_plan: Dict[str, Any]


def estimate_position(profile_provider: ProfileProvider, asset_id: str, site_id: str,
                      observations: Any, now_iso: str, estimate_id: Optional[str] = None) -> EstimateResult:
    """算出位置估算＋is_latest 切換計畫。輸入非法→ValidationError；無 active profile→NoActiveProfile；空觀測→NoUsableObservation。"""
    if not is_uuid(asset_id):
        raise ValidationError("asset_id 必須是 UUID")
    if not is_uuid(site_id):
        raise ValidationError("site_id 必須是 UUID")
    validate_timestamp(now_iso)
    if not isinstance(observations, list) or len(observations) < 1:
        raise NoUsableObservation("觀測集必須是非空陣列")
    candidates: List[CandidateObservation] = [_to_candidate(o) for o in observations]
    profile = profile_provider.active_profile(site_id)
    if profile is None:
        raise NoActiveProfile("site %s 無 active position_profile" % site_id)
    estimate = build_estimate(asset_id, candidates, profile, now_iso, estimate_id=estimate_id)
    plan = latest_switch_plan(asset_id, estimate.id)
    return EstimateResult(estimate=estimate, switch_plan=plan)
