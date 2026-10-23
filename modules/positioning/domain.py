"""positioning 領域模型：由一批候選觀測＋設定檔算出單一位置估算（純 Python）。

純標準庫（datetime/uuid/dataclasses），不依賴 fastapi/sqlalchemy，供 application/adapter 共用與單元測試。
對齊字典 §5.3/§5.4 與契約 PositionEstimate（id/asset_id/estimated_at/source_type/quality_score/quality_band/
simulated/explanation 必填；lat/long/accuracy/floor_id/local_* /zone_id 可空）。

鐵則：
- 來源勝出＝分數最高之觀測；其餘記入 explanation.rejected（附原因）。
- quality_score∈[0,100]＝來源基礎權重 − 精度懲罰 − 新鮮度懲罰（clamp）。
- quality_band：過舊→stale；否則依分數門檻 excellent/good/fair/poor。
- simulated：勝出觀測 simulated 則估算 simulated=true（支援 include_simulated 過濾）。
- source_observation_ids 至少一筆（勝出觀測 id）。空觀測→NoUsableObservation。
- is_latest 切換為純決策（翻舊 false＋設新 true＋每 asset 鎖需求）；真正落庫/交易於 T08C。
"""
from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

SOURCE_TYPES = ("gps", "ble_associated_gps", "ble_rssi", "wifi_scan", "uwb_range", "manual", "simulator")
QUALITY_BANDS = ("excellent", "good", "fair", "poor", "stale")

# 來源基礎品質權重（§5.4 勝出來源品質序；可由 profile 覆寫）。
SOURCE_BASE = {
    "gps": 90.0, "uwb_range": 85.0, "ble_associated_gps": 80.0,
    "wifi_scan": 60.0, "ble_rssi": 50.0, "manual": 40.0, "simulator": 30.0,
}

# profile 參數預設（position_profiles.parameters，T08C 由真機讀入）。
_DEFAULTS = {
    "max_age_seconds": 300.0,          # 超過此齡＝stale
    "accuracy_weight": 0.5,            # 每公尺精度懲罰（上限 100m）
    "freshness_penalty_max": 20.0,     # 新鮮度懲罰上限
    "band_excellent": 85.0,
    "band_good": 70.0,
    "band_fair": 50.0,
}


class ValidationError(Exception):
    """輸入結構/值不合法。"""


class NoUsableObservation(Exception):
    """無可用觀測（空集合）＝無法產出估算。"""


def is_uuid(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


def validate_timestamp(value: Any) -> str:
    """tz-aware ISO-8601（RFC3339 'T' 分隔）；否則 ValidationError（承接 T07B/T08 慣例）。"""
    if not isinstance(value, str) or value.strip() == "":
        raise ValidationError("timestamp 必須是非空字串")
    s = value.strip()
    if len(s) < 11 or s[10] != "T":
        raise ValidationError("timestamp 須為 RFC3339 date-time、以大寫 'T' 分隔: %r" % value)
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        raise ValidationError("timestamp 非合法 ISO-8601: %r" % value)
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValidationError("timestamp 須帶時區: %r" % value)
    return value


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.strip().replace("Z", "+00:00"))


@dataclass(frozen=True)
class CandidateObservation:
    id: str
    source_type: str
    observed_at: str
    simulated: bool = False
    accuracy_m: Optional[float] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    floor_id: Optional[str] = None
    local_x: Optional[float] = None
    local_y: Optional[float] = None
    local_z: Optional[float] = None


def _params(profile: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not profile:
        return {}
    return profile.get("parameters", profile) or {}


def _profile_get(profile: Optional[Dict[str, Any]], key: str) -> float:
    params = _params(profile)
    if key in params and params[key] is not None:
        return float(params[key])
    return float(_DEFAULTS[key])


def _source_base(profile: Optional[Dict[str, Any]], source_type: str) -> float:
    """來源基礎權重；profile.parameters.source_base（dict）可覆寫個別來源，否則用 SOURCE_BASE 預設。"""
    override = _params(profile).get("source_base")
    if isinstance(override, dict) and source_type in override and override[source_type] is not None:
        return float(override[source_type])
    return SOURCE_BASE[source_type]


def has_position(obs: "CandidateObservation") -> bool:
    """觀測是否帶可定位位置：戶外 lat/long 成對，或室內 local_x/local_y。"""
    return (obs.latitude is not None and obs.longitude is not None) or \
           (obs.local_x is not None and obs.local_y is not None)


def validate_candidate(obs: "CandidateObservation") -> None:
    """觀測格式不變量（對齊 0011 CHECK／字典 §5.4）：accuracy>=0、lat/long 範圍＋成對。

    拒絕負精度（否則成為負懲罰＝加分）、越界座標、lat-only/long-only（未成對）。
    「須有可定位位置」之要求只對『勝出者』強制（見 build_estimate），非勝出之無位置觀測（如純 ble_rssi）仍可為候選。
    """
    # 非有限值（NaN/Infinity）一律拒：否則 NaN 的 <0／範圍比較恆 False 會誤放行、並使分數變 NaN（Codex R3 M-b）。
    for fld in ("accuracy_m", "latitude", "longitude", "local_x", "local_y", "local_z"):
        v = getattr(obs, fld)
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)):
            raise ValidationError("%s 必須是有限數值（拒 NaN/Infinity）: %r" % (fld, v))
    if obs.accuracy_m is not None and float(obs.accuracy_m) < 0:
        raise ValidationError("accuracy_m 不可為負: %r" % obs.accuracy_m)
    lat, lon = obs.latitude, obs.longitude
    if (lat is None) != (lon is None):
        raise ValidationError("latitude/longitude 必須成對提供或同時省略")
    if lat is not None and not (-90 <= float(lat) <= 90):
        raise ValidationError("latitude 超範圍: %r" % lat)
    if lon is not None and not (-180 <= float(lon) <= 180):
        raise ValidationError("longitude 超範圍: %r" % lon)


def age_seconds(obs: CandidateObservation, now_iso: str) -> float:
    return (_parse(now_iso) - _parse(obs.observed_at)).total_seconds()


def is_stale(obs: CandidateObservation, profile: Optional[Dict[str, Any]], now_iso: str) -> bool:
    return age_seconds(obs, now_iso) > _profile_get(profile, "max_age_seconds")


def score_observation(obs: CandidateObservation, profile: Optional[Dict[str, Any]], now_iso: str) -> float:
    """[0,100]＝來源基礎權重 − 精度懲罰 − 新鮮度懲罰（clamp）。"""
    if obs.source_type not in SOURCE_TYPES:
        raise ValidationError("source_type 不在列舉: %r" % obs.source_type)
    base = _source_base(profile, obs.source_type)
    acc_pen = 0.0
    if obs.accuracy_m is not None:
        # 計分入口自防：拒非有限/負精度（否則負懲罰＝加分、NaN 汙染分數）（Codex R3 M-b）。
        if isinstance(obs.accuracy_m, bool) or not isinstance(obs.accuracy_m, (int, float)) \
                or not math.isfinite(obs.accuracy_m) or float(obs.accuracy_m) < 0:
            raise ValidationError("accuracy_m 必須是非負有限數值: %r" % obs.accuracy_m)
        acc_pen = min(float(obs.accuracy_m), 100.0) * _profile_get(profile, "accuracy_weight")
    max_age = _profile_get(profile, "max_age_seconds")
    age = age_seconds(obs, now_iso)
    fresh_pen = 0.0
    if age > 0 and max_age > 0:
        fresh_pen = min(age / max_age, 1.0) * _profile_get(profile, "freshness_penalty_max")
    score = base - acc_pen - fresh_pen
    return max(0.0, min(100.0, round(score, 2)))


def band_for(score: float, stale: bool, profile: Optional[Dict[str, Any]] = None) -> str:
    if stale:
        return "stale"
    if score >= _profile_get(profile, "band_excellent"):
        return "excellent"
    if score >= _profile_get(profile, "band_good"):
        return "good"
    if score >= _profile_get(profile, "band_fair"):
        return "fair"
    return "poor"


def select_winner(observations: List[CandidateObservation], profile: Optional[Dict[str, Any]], now_iso: str
                  ) -> Tuple[CandidateObservation, float, List[Dict[str, Any]]]:
    """回 (勝出觀測, 勝出分數, rejected 清單[{id,reason,score}])；空→NoUsableObservation。

    勝出＝分數最高（並列取先出現者）；其餘記 rejected。
    """
    if not observations:
        raise NoUsableObservation("無候選觀測")
    scored = [(o, score_observation(o, profile, now_iso)) for o in observations]
    winner, win_score = scored[0]
    for o, sc in scored[1:]:
        if sc > win_score:
            winner, win_score = o, sc
    rejected = [{"id": o.id, "reason": "lower_score", "score": sc}
                for o, sc in scored if o.id != winner.id]
    return winner, win_score, rejected


@dataclass(frozen=True)
class PositionEstimate:
    id: str
    asset_id: str
    estimated_at: str
    source_type: str
    quality_score: float
    quality_band: str
    simulated: bool
    explanation: Dict[str, Any]
    source_observation_ids: List[str]
    profile_id: Optional[str] = None
    profile_version: Optional[int] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    accuracy_m: Optional[float] = None
    floor_id: Optional[str] = None
    local_x: Optional[float] = None
    local_y: Optional[float] = None
    local_z: Optional[float] = None
    zone_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for k, v in self.__dict__.items():
            if v is not None:
                out[k] = v
        return out


def build_estimate(asset_id: str, observations: List[CandidateObservation],
                   profile: Optional[Dict[str, Any]], now_iso: str,
                   estimate_id: Optional[str] = None) -> PositionEstimate:
    """由觀測集算出單一位置估算（勝出來源＋品質分數/band＋explanation＋simulated）。"""
    if not is_uuid(asset_id):
        raise ValidationError("asset_id 必須是 UUID")
    validate_timestamp(now_iso)
    if not observations:
        raise NoUsableObservation("無候選觀測")
    for o in observations:
        validate_timestamp(o.observed_at)
        if not is_uuid(o.id):
            raise ValidationError("observation.id 必須是 UUID")
        validate_candidate(o)
    winner, win_score, rejected = select_winner(observations, profile, now_iso)
    if not has_position(winner):
        # 勝出觀測必須可定位（否則無法產出位置估算；純 ble_rssi 多點定位屬進階演算法另案）。
        raise NoUsableObservation("勝出觀測無可定位位置（需戶外 lat/long 或室內 local_x/local_y）: %s" % winner.id)
    # 戶外結果（有 lat/long）須帶 accuracy_m（字典 §5.4「戶外結果時 lat/long/accuracy 必填」）。
    if winner.latitude is not None and winner.longitude is not None and winner.accuracy_m is None:
        raise ValidationError("戶外勝出觀測須帶 accuracy_m（§5.4 戶外 lat/long/accuracy 必填）: %s" % winner.id)
    # profile 追溯（0011 position_estimates.profile_id/profile_version NN）＝fail-closed：
    # 缺 id/version 無法可靠落庫，直接拒（不靜默省略）（Codex R3 M-a）。
    pid = profile.get("id") if isinstance(profile, dict) else None
    pver = profile.get("version") if isinstance(profile, dict) else None
    if not is_uuid(pid):
        raise ValidationError("profile 缺合法 id（position_estimates.profile_id NN，fail-closed）")
    if isinstance(pver, bool) or not isinstance(pver, int) or pver < 1:
        raise ValidationError("profile 缺合法 version（position_estimates.profile_version NN，fail-closed）")
    stale = is_stale(winner, profile, now_iso)
    band = band_for(win_score, stale, profile)
    subscores = {o.id: score_observation(o, profile, now_iso) for o in observations}
    explanation = {
        "winner": winner.id,
        "winner_source": winner.source_type,
        "subscores": subscores,
        "rejected": rejected,
        "stale": stale,
        "switch_reason": "highest_score" if not rejected else "highest_score_over_%d_candidates" % len(observations),
    }
    return PositionEstimate(
        id=estimate_id if (estimate_id and is_uuid(estimate_id)) else str(uuid.uuid4()),
        asset_id=(str(uuid.UUID(asset_id)) if is_uuid(asset_id) else asset_id),  # 正規化 UUID 文字（鎖鍵/過濾一致，Codex R3 Major）
        estimated_at=winner.observed_at, source_type=winner.source_type,
        quality_score=win_score, quality_band=band, simulated=bool(winner.simulated),
        explanation=explanation, source_observation_ids=[winner.id],
        profile_id=pid,
        profile_version=int(pver),
        latitude=winner.latitude, longitude=winner.longitude, accuracy_m=winner.accuracy_m,
        floor_id=winner.floor_id, local_x=winner.local_x, local_y=winner.local_y, local_z=winner.local_z,
        zone_id=None,
    )


def latest_switch_plan(asset_id: str, new_estimate_id: str) -> Dict[str, Any]:
    """is_latest 切換純決策：翻舊（該 asset 現有 is_latest→false）＋設新（new→true）＋每 asset 鎖需求。

    真正落庫/單一交易於 T08C；本函式只產出指令意圖，供 adapter 在單一交易＋每 asset 鎖內執行。
    """
    if not is_uuid(asset_id) or not is_uuid(new_estimate_id):
        raise ValidationError("asset_id/new_estimate_id 必須是 UUID")
    return {
        "asset_id": asset_id,
        "demote": {"where": "asset_id=%s AND is_latest" % asset_id, "set_is_latest": False},
        "promote": {"estimate_id": new_estimate_id, "set_is_latest": True},
        "requires_lock": True,
        "must_be_single_transaction": True,
    }
