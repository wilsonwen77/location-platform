"""safety 領域模型（PLATFORM-T09a 安全事件 domain）：由觸發/證據建安全事件＋狀態機＋人工確認閘。純標準庫。

對齊 construction-blueprint/04 安全感測服務規格：
- §1 確定性：相同輸入與規則版本必得相同結果（故 event_id 必填、由觸發端給穩定 ID §9.3；domain 不自產隨機 ID）；服務不越權替真人做醫療/救援結論。
- §6/§7/§8 證據：裝置觀測≠人的醫療狀態；人狀態推論需證據覆蓋各必要面向，否則不硬判：
    跌倒 fall_suspected 需三段證據（impact_candidate＋posture_or_motion_change＋post_impact_stillness §8.1）；
    靜止 immobility_suspected 需同時滿足（在線/綁定/動作品質/未分離/場景允許 §7）；
    §8.3：任何 contradicting 證據（時間不可信/未佩戴/取樣不足/缺 gyro 等）→ not_evaluable，不以較少/矛盾資料硬判。
- §9.1 觸發來源：對外 API 契約用 auto_fall（自動跌倒必標、不可偽裝人工 SOS）；本 domain/持久化沿用既有列舉 auto_rule。
    凍結映射（Wilson 2026-10-24 拍板）：API auto_fall ↔ 持久化 auto_rule，不修改 migration 0005。
- §9.2 狀態機：open → acknowledged → in_progress → resolved；任何進行中 → cancelled。
    acknowledged/in_progress/resolved/cancelled 皆屬人工處置，需「已驗證授權情境」ActorContext（否則 HumanConfirmationRequired）；
    cancelled 取消意圖被接受、原事件不可刪；resolved 必須有結案碼與說明（不等同醫療結果）。
- §8.2 管理員不得刪事件，只能確認/分類/結案並留原因。

狀態不可旁路（邊界說明，Wilson 2026-10-24 拍板）：SafetyEvent 為「不可變值物件快照」，只能經 build_event（status=open, v1）或
apply_transition（樂觀鎖＋合法轉移＋人工確認閘）建立；直接 SafetyEvent(...) 建構或 dataclasses.replace() 皆被建構守衛擋下
（StateBypassError）。evidence 於建立時深凍為唯讀對映（MappingProxyType），驗證後不可竄改。
純 domain 層無法在 Python 內防堵同程序之刻意低階竄改（object.__setattr__、pickle 還原、直呼私有 _replace_event），此非本卡防守邊界；
狀態一致性之「不可偽造」最終保證在 DB 持久化邊界（T09b：UPDATE ... WHERE aggregate_version=expected 樂觀鎖＋狀態 CHECK）。
授權分層：domain 不自行驗權（屬 app 層），apply_transition 要求已於 app 層驗證之 ActorContext、僅記 actor_id。

本模組只含「事件生命週期之內部判定」（純函式），不含對外發送/升級通知/真人安全最終決策（紅線，另卡）。
對外錯誤碼（apps/api-host 映射）：EvidenceInsufficient→422 SAFETY_EVENT_EVIDENCE_INSUFFICIENT、
HumanConfirmationRequired→409 HUMAN_CONFIRMATION_REQUIRED、InvalidTransition→409 SAFETY_EVENT_TRANSITION_INVALID、
AggregateVersionConflict→412 AGGREGATE_VERSION_CONFLICT、ValidationError→400 VALIDATION_FAILED、
StateBypassError→500（內部錯誤；不應由合法呼叫路徑觸發）。
"""
from __future__ import annotations

import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Any, Dict, List, Optional, Tuple

# 對齊 migration 0005 safety_events CHECK 列舉。
EVENT_TYPES = (
    "sos", "fall_suspected", "immobility_suspected", "temperature_high", "temperature_low",
    "tamper_suspected", "battery_low", "battery_critical", "sensor_degraded", "device_offline",
    "binding_separation_suspected",
    # PLATFORM-GEOFENCE-DWELL-EVENTS（0022）：電子圍籬進出＋久待。
    "geofence_enter", "geofence_exit", "dwell",
    # PLATFORM-DISPATCH-EVENTS（0024）：人員調度（緊急勞動力調度、非常態監控）。
    "dispatch_available", "dispatch_assigned", "off_site",
)
# §9.1 對外 API 契約觸發來源（自動跌倒必標 auto_fall、不可偽裝人工 SOS）。
API_TRIGGER_SOURCES = ("app_button", "hardware_button", "auto_fall", "caregiver", "api_integration", "simulator")
# 持久化列舉（對齊 migration 0005 safety_events CHECK；不改 migration）。
TRIGGER_SOURCES = ("app_button", "hardware_button", "auto_rule", "caregiver", "api_integration", "simulator")
# 凍結映射（Wilson 2026-10-24 拍板）：API ↔ 持久化；差異僅 auto_fall↔auto_rule，其餘同值。
_TRIGGER_API_TO_STORED = {"auto_fall": "auto_rule"}
_TRIGGER_STORED_TO_API = {"auto_rule": "auto_fall"}
SEVERITIES = ("info", "warning", "high", "critical")
STATUSES = ("open", "acknowledged", "in_progress", "resolved", "cancelled")
CONFIRM_CLASSIFICATIONS = ("human_confirmed", "false_alarm", "unable_to_confirm")
# 未結案集合（schema safety_events_open_dedupe：同 tenant+type+dedupe_key 僅一未結）。
OPEN_STATUSES = ("open", "acknowledged", "in_progress")
TERMINAL_STATUSES = ("resolved", "cancelled")
EVIDENCE_ROLES = ("trigger", "supporting", "contradicting")
# 已驗證授權操作者種類（04 §9.2：具權限真人 or 核准整合方）。
ACTOR_KINDS = ("human", "approved_integration")

# 人狀態推論需覆蓋的必要證據面向（04 §7/§8）：任一缺→不硬判；§8.3：任何 contradicting→not_evaluable。
_REQUIRED_EVIDENCE_TYPES = {
    # §8.1 跌倒三段判定。
    "fall_suspected": ("impact_candidate", "posture_or_motion_change", "post_impact_stillness"),
    # §7 人的長時間靜止需同時成立之條件。
    "immobility_suspected": ("device_online", "carrier_bound", "motion_quality_ok",
                             "position_no_separation", "scenario_allowed"),
}
# 工程預設嚴重度（profile 可覆寫；domain 僅給確定性預設）。
_DEFAULT_SEVERITY = {
    "sos": "critical", "fall_suspected": "high", "immobility_suspected": "high",
    "temperature_high": "warning", "temperature_low": "warning", "tamper_suspected": "high",
    "battery_low": "warning", "battery_critical": "high", "sensor_degraded": "warning",
    "device_offline": "warning", "binding_separation_suspected": "high",
    # 圍籬/久待預設 warning（profile 可覆寫；0022）。
    "geofence_enter": "warning", "geofence_exit": "warning", "dwell": "warning",
    # 人員調度（0024）：off_site 預設 warning、available/assigned 預設 info。
    "dispatch_available": "info", "dispatch_assigned": "info", "off_site": "warning",
}
# 合法狀態轉移（04 §9.2）。
_VALID_TRANSITIONS = {
    "open": ("acknowledged", "cancelled"),
    "acknowledged": ("in_progress", "resolved", "cancelled"),
    "in_progress": ("resolved", "cancelled"),
    "resolved": (),
    "cancelled": (),
}
# 需「已驗證授權情境」actor 的轉移（04 §9.2：皆屬人工處置）。
_ACTOR_REQUIRED = ("acknowledged", "in_progress", "resolved", "cancelled")


class ValidationError(Exception):
    """請求結構/值不合法 → 400 VALIDATION_FAILED。"""


class EvidenceInsufficient(Exception):
    """證據不足以升級為安全事件 → 422 SAFETY_EVENT_EVIDENCE_INSUFFICIENT。"""


class HumanConfirmationRequired(Exception):
    """此轉移需已驗證授權情境 → 409 HUMAN_CONFIRMATION_REQUIRED。"""


class InvalidTransition(Exception):
    """狀態轉移不合法 → 409 SAFETY_EVENT_TRANSITION_INVALID。"""


class AggregateVersionConflict(Exception):
    """樂觀鎖版本不符 → 412 AGGREGATE_VERSION_CONFLICT。"""


class StateBypassError(Exception):
    """嘗試繞過狀態機直接建構/竄改 SafetyEvent → 阻擋（內部不變量，不應由合法路徑觸發）。"""


def is_uuid(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


# 建構守衛：SafetyEvent 只能在此旗標開啟的範圍內（build_event/_replace_event）被建立。
_construction = threading.local()


@contextmanager
def _internal_construction():
    prev = getattr(_construction, "ok", False)
    _construction.ok = True
    try:
        yield
    finally:
        _construction.ok = prev


@dataclass(frozen=True)
class ActorContext:
    """已於 app 層完成授權驗證的操作者情境（04 §9.2：具權限真人或核准整合方）。

    domain 不自行驗權（屬 app 層）；此型別要求呼叫端明示 authorization_verified=True 並帶合法 actor_id/actor_kind。
    僅傳 UUID 字串不再被接受為授權，杜絕「只驗格式卻看似在驗權」。
    """
    actor_id: str
    actor_kind: str
    authorization_verified: bool = False


def _is_authorized_actor(actor: Any) -> bool:
    """app 層已驗證之授權情境才算數（domain 僅記錄、不自行驗權）。"""
    return (
        isinstance(actor, ActorContext)
        and actor.authorization_verified is True
        and actor.actor_kind in ACTOR_KINDS
        and is_uuid(actor.actor_id)
    )


def trigger_source_from_api(api_value: Any) -> str:
    """API 觸發來源 → 持久化值（§9.1 凍結映射：auto_fall→auto_rule，其餘同值）。"""
    if api_value not in API_TRIGGER_SOURCES:
        raise ValidationError("trigger_source(API) 不在列舉: %r" % api_value)
    return _TRIGGER_API_TO_STORED.get(api_value, api_value)


def trigger_source_to_api(stored_value: Any) -> str:
    """持久化觸發來源 → API 值（§9.1 凍結映射：auto_rule→auto_fall，其餘同值）。"""
    if stored_value not in TRIGGER_SOURCES:
        raise ValidationError("trigger_source(stored) 不在列舉: %r" % stored_value)
    return _TRIGGER_STORED_TO_API.get(stored_value, stored_value)


def validate_timestamp(value: Any) -> str:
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


@dataclass(frozen=True)
class SafetyEvent:
    id: str
    device_id: str
    event_type: str
    trigger_source: str
    severity: str
    status: str
    dedupe_key: str
    first_detected_at: str
    last_detected_at: str
    rule_version: str
    aggregate_version: int
    asset_id: Optional[str] = None
    # subject_ref（聯盟接通對象）＝ asset_id（既有欄）；external_ref＝機構自有 opaque 鍵（去敏：平台不存真名）；
    # floor_id/zone_id＝事件樓層/區域（0013 facilities）。皆可空、相容舊資料。
    external_ref: Optional[str] = None
    floor_id: Optional[str] = None
    zone_id: Optional[str] = None
    engineering_score: Optional[float] = None
    evidence: Tuple[Dict[str, Any], ...] = ()
    acknowledged_by: Optional[str] = None
    resolution_code: Optional[str] = None
    resolution_note: Optional[str] = None
    cancel_source: Optional[str] = None
    cancel_reason: Optional[str] = None

    def __post_init__(self) -> None:
        # 建構守衛：禁止外部直接建構或 dataclasses.replace 繞過狀態機（樂觀鎖＋合法轉移＋人工確認閘）。
        if not getattr(_construction, "ok", False):
            raise StateBypassError(
                "SafetyEvent 僅能經 build_event/apply_transition 建立；"
                "禁止直接建構或 dataclasses.replace 繞過樂觀鎖＋合法轉移＋人工確認閘")

    def is_open(self) -> bool:
        return self.status in OPEN_STATUSES

    def to_dict(self) -> Dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if v is not None and v != ()}


def _validate_evidence(evidence: Any) -> Tuple[Dict[str, Any], ...]:
    if evidence is None:
        return ()
    if not isinstance(evidence, (list, tuple)):
        raise ValidationError("evidence 必須是陣列")
    out: List[Dict[str, Any]] = []
    for e in evidence:
        if not isinstance(e, dict):
            raise ValidationError("evidence 每項必須是物件")
        role = e.get("role")
        if role not in EVIDENCE_ROLES:
            raise ValidationError("evidence.role 不在列舉: %r" % role)
        if not is_uuid(e.get("evidence_id")):
            raise ValidationError("evidence.evidence_id 必須是 UUID")
        et = e.get("evidence_type")
        if et is not None and (not isinstance(et, str) or et.strip() == ""):
            raise ValidationError("evidence.evidence_type 須為非空字串或省略")
        # 深凍：唯讀對映，驗證後不可竄改（不可變快照；04 證據可追溯語意）。
        out.append(MappingProxyType(dict(e)))
    return tuple(out)


def _require_evidence_coverage(event_type: str, ev: Tuple[Dict[str, Any], ...]) -> None:
    """人狀態推論（跌倒/靜止）需證據覆蓋各必要面向，且無任何矛盾訊號，否則不硬判（04 §7/§8/§8.1/§8.3）。

    §8.3：任何 contradicting 證據（時間不可信/未佩戴/取樣不足/缺 gyro 等品質或反向訊號）→ not_evaluable。
    §8.1/§7：每個必要 evidence_type 需有一筆 trigger/supporting 證據；缺任一 → EvidenceInsufficient。
    """
    required = _REQUIRED_EVIDENCE_TYPES.get(event_type)
    if not required:
        return
    # §8.3 降級：只要出現任何 contradicting 證據就不硬判（不論其 evidence_type）。
    contradicting = [e.get("evidence_type") for e in ev if e.get("role") == "contradicting"]
    if contradicting:
        raise EvidenceInsufficient(
            "%s 有 contradicting 證據 %s（04 §8.3 not_evaluable：時間不可信/未佩戴/取樣不足/缺 gyro 等）→ 不硬判"
            % (event_type, contradicting))
    supporting = {e.get("evidence_type") for e in ev if e.get("role") in ("trigger", "supporting")}
    missing = [t for t in required if t not in supporting]
    if missing:
        raise EvidenceInsufficient(
            "%s 缺必要證據面向 %s（04 §7/§8 不以較少資料硬判）" % (event_type, missing))


def build_event(event_type: str, trigger_source: str, device_id: str, dedupe_key: str,
                detected_at: str, rule_version: str, event_id: Optional[str] = None, *, evidence: Any = None,
                asset_id: Optional[str] = None, severity: Optional[str] = None,
                engineering_score: Optional[float] = None,
                external_ref: Optional[str] = None, floor_id: Optional[str] = None,
                zone_id: Optional[str] = None) -> SafetyEvent:
    """由觸發/證據建安全事件（status=open, aggregate_version=1）。純函式＋確定性：相同輸入必得相同事件。

    event_id 必填且須為穩定 UUID（由觸發端先產生 §9.3；domain 不自產隨機 ID，確保 §1 確定性）。
    預設 None 使「完全省略」與「傳 None」一致映射為 ValidationError（VALIDATION_FAILED），不漏成 TypeError/500。
    trigger_source 收 §9.1 對外 API 值（auto_fall…）；內部映射並存入持久化值（auto_rule…）。
    """
    if event_type not in EVENT_TYPES:
        raise ValidationError("event_type 不在列舉: %r" % event_type)
    # §9.1：收 API 觸發來源（auto_fall），映射為持久化值（auto_rule）後存入。
    stored_trigger = trigger_source_from_api(trigger_source)
    if not is_uuid(event_id):
        raise ValidationError("event_id 必填且須為 UUID（確定性；穩定事件 ID 由觸發端產生，04 §1/§9.3）")
    if not is_uuid(device_id):
        raise ValidationError("device_id 必須是 UUID")
    if asset_id is not None and not is_uuid(asset_id):
        raise ValidationError("asset_id 必須是 UUID 或省略")
    # 聯盟接通對象欄（PLATFORM-EVENT-SUBJECT-REF）：floor/zone 為 UUID（對齊 0013 facilities 複合 FK），
    # zone 須隸屬 floor（domain 層亦擋，與 migration 0021 CHECK 一致、fail-closed）；
    # external_ref＝機構自有 opaque 鍵（1..128；去敏：平台不解析語意、不存真名）。
    if floor_id is not None and not is_uuid(floor_id):
        raise ValidationError("floor_id 必須是 UUID 或省略")
    if zone_id is not None and not is_uuid(zone_id):
        raise ValidationError("zone_id 必須是 UUID 或省略")
    if zone_id is not None and floor_id is None:
        raise ValidationError("zone_id 需同時提供 floor_id（區域須隸屬樓層）")
    if external_ref is not None and (not isinstance(external_ref, str) or not (1 <= len(external_ref) <= 128)):
        raise ValidationError("external_ref 須為 1..128 字串或省略（機構自有 opaque 鍵）")
    if not isinstance(dedupe_key, str) or not (1 <= len(dedupe_key) <= 192):
        raise ValidationError("dedupe_key 須為 1..192 字串")
    if not isinstance(rule_version, str) or rule_version == "":
        raise ValidationError("rule_version 必填")
    validate_timestamp(detected_at)
    if severity is None:
        severity = _DEFAULT_SEVERITY[event_type]
    if severity not in SEVERITIES:
        raise ValidationError("severity 不在列舉: %r" % severity)
    if engineering_score is not None:
        if isinstance(engineering_score, bool) or not isinstance(engineering_score, (int, float)) \
                or not (0 <= float(engineering_score) <= 100):
            raise ValidationError("engineering_score 須為 0..100")
    ev = _validate_evidence(evidence)
    # 04 §7/§8/§8.3：人狀態相關推論（跌倒三段/靜止多條件）需證據覆蓋且無矛盾訊號，否則不硬判。
    _require_evidence_coverage(event_type, ev)
    with _internal_construction():
        return SafetyEvent(
            id=str(uuid.UUID(event_id)), device_id=str(uuid.UUID(device_id)), event_type=event_type,
            trigger_source=stored_trigger, severity=severity, status="open", dedupe_key=dedupe_key,
            first_detected_at=detected_at, last_detected_at=detected_at, rule_version=rule_version,
            aggregate_version=1, asset_id=(str(uuid.UUID(asset_id)) if asset_id else None),
            external_ref=external_ref,
            floor_id=(str(uuid.UUID(floor_id)) if floor_id else None),
            zone_id=(str(uuid.UUID(zone_id)) if zone_id else None),
            engineering_score=(float(engineering_score) if engineering_score is not None else None),
            evidence=ev,
        )


# 規則衍生（圍籬/久待）事件型別：非 API 觸發、持久化 trigger_source='auto_rule'。
_RULE_EVENT_TYPES = ("geofence_enter", "geofence_exit", "dwell")


def build_geofence_event(event_type: str, device_id: str, dedupe_key: str, detected_at: str,
                         rule_version: str, event_id: str, *, asset_id: Optional[str] = None,
                         floor_id: Optional[str] = None, zone_id: Optional[str] = None) -> SafetyEvent:
    """規則衍生（圍籬/久待）事件建構：持久化 trigger_source='auto_rule'（規則引擎產生、非 API 觸發）。

    PLATFORM-LIVE-WIRING-DEV：供 worker tick 把 evaluate_asset_geofence 之決策落成 safety_event。
    純新增、不改既有 build_event/評估決策。沿用 build_event 之 uuid/zone-floor/dedupe/rule_version/timestamp/severity
    驗證與 SafetyEvent 狀態機建構守衛。僅接受圍籬/久待事件型別——杜絕以本函式繞過 SOS 家族之 API trigger 把關
    （auto_fall 跌倒專用 trigger 不得由此挪用；語意紅線）。status=open、aggregate_version=1、確定性（相同輸入同事件）。
    """
    if event_type not in _RULE_EVENT_TYPES:
        raise ValidationError("build_geofence_event 僅接受規則衍生事件型別（geofence_enter/geofence_exit/dwell）: %r" % event_type)
    if not is_uuid(event_id):
        raise ValidationError("event_id 必填且須為 UUID（確定性；穩定事件 ID 由觸發端產生）")
    if not is_uuid(device_id):
        raise ValidationError("device_id 必須是 UUID")
    if asset_id is not None and not is_uuid(asset_id):
        raise ValidationError("asset_id 必須是 UUID 或省略")
    if floor_id is not None and not is_uuid(floor_id):
        raise ValidationError("floor_id 必須是 UUID 或省略")
    if zone_id is not None and not is_uuid(zone_id):
        raise ValidationError("zone_id 必須是 UUID 或省略")
    if zone_id is not None and floor_id is None:
        raise ValidationError("zone_id 需同時提供 floor_id（區域須隸屬樓層）")
    if not isinstance(dedupe_key, str) or not (1 <= len(dedupe_key) <= 192):
        raise ValidationError("dedupe_key 須為 1..192 字串")
    if not isinstance(rule_version, str) or rule_version == "":
        raise ValidationError("rule_version 必填")
    validate_timestamp(detected_at)
    severity = _DEFAULT_SEVERITY[event_type]
    if severity not in SEVERITIES:  # 沿用 build_event 之 severity 驗證（防 _DEFAULT_SEVERITY 漂移）
        raise ValidationError("severity 不在列舉: %r" % severity)
    with _internal_construction():
        return SafetyEvent(
            id=str(uuid.UUID(event_id)), device_id=str(uuid.UUID(device_id)), event_type=event_type,
            trigger_source="auto_rule", severity=severity, status="open", dedupe_key=dedupe_key,
            first_detected_at=detected_at, last_detected_at=detected_at, rule_version=rule_version,
            aggregate_version=1, asset_id=(str(uuid.UUID(asset_id)) if asset_id else None),
            floor_id=(str(uuid.UUID(floor_id)) if floor_id else None),
            zone_id=(str(uuid.UUID(zone_id)) if zone_id else None),
            evidence=(),
        )


def apply_transition(event: SafetyEvent, new_status: str, expected_version: int, *,
                     actor: Optional[ActorContext] = None, resolution_code: Optional[str] = None,
                     resolution_note: Optional[str] = None, cancel_source: Optional[str] = None,
                     cancel_reason: Optional[str] = None) -> SafetyEvent:
    """套用狀態轉移（樂觀鎖＋合法轉移＋人工確認閘）。回新事件（aggregate_version+1）。

    版本不符→AggregateVersionConflict；非法轉移（含自轉、終態再轉）→InvalidTransition；
    缺已驗證授權情境→HumanConfirmationRequired；
    resolved 缺結案碼/說明、cancelled 缺來源/理由→ValidationError。原事件不可刪（只轉狀態、保留歷史欄位）。
    """
    if new_status not in STATUSES:
        raise ValidationError("status 不在列舉: %r" % new_status)
    if not isinstance(expected_version, int) or isinstance(expected_version, bool):
        raise ValidationError("expected_version 必須是整數")
    if expected_version != event.aggregate_version:
        raise AggregateVersionConflict(
            "版本不符：expected=%s current=%s" % (expected_version, event.aggregate_version))
    allowed = _VALID_TRANSITIONS.get(event.status, ())
    if new_status not in allowed:
        raise InvalidTransition("%s → %s 非合法轉移" % (event.status, new_status))
    # 人工確認閘（04 §9.2）：需已於 app 層驗證之授權情境（ActorContext）；domain 不自行驗權、僅記 actor_id。
    if new_status in _ACTOR_REQUIRED and not _is_authorized_actor(actor):
        raise HumanConfirmationRequired("%s 轉移需已驗證授權情境（ActorContext）" % new_status)
    changes: Dict[str, Any] = {"status": new_status, "aggregate_version": event.aggregate_version + 1}
    if new_status == "acknowledged":
        changes["acknowledged_by"] = str(uuid.UUID(actor.actor_id))
    if new_status == "resolved":
        if not isinstance(resolution_code, str) or not (1 <= len(resolution_code.strip()) <= 64):
            raise ValidationError("resolved 需 resolution_code（strip 後 1..64 非空）")
        if not isinstance(resolution_note, str) or resolution_note.strip() == "":
            raise ValidationError("resolved 需 resolution_note（非空；不等同醫療結果）")
        changes["resolution_code"] = resolution_code.strip()
        changes["resolution_note"] = resolution_note
    if new_status == "cancelled":
        if not isinstance(cancel_source, str) or cancel_source.strip() == "":
            raise ValidationError("cancelled 需 cancel_source")
        if not isinstance(cancel_reason, str) or cancel_reason.strip() == "":
            raise ValidationError("cancelled 需 cancel_reason（取消意圖被接受、原事件不可刪）")
        changes["cancel_source"] = cancel_source
        changes["cancel_reason"] = cancel_reason
    return _replace_event(event, **changes)


def apply_confirmation(event: SafetyEvent, classification: str, expected_version: int, *,
                       actor: Optional[ActorContext] = None) -> SafetyEvent:
    """保存真人分類但不偷改生命週期狀態；分類不是醫療診斷，也不等同結案。"""
    if classification not in CONFIRM_CLASSIFICATIONS:
        raise ValidationError("classification 不在列舉: %r" % classification)
    if not isinstance(expected_version, int) or isinstance(expected_version, bool):
        raise ValidationError("expected_version 必須是整數")
    if expected_version != event.aggregate_version:
        raise AggregateVersionConflict(
            "版本不符：expected=%s current=%s" % (expected_version, event.aggregate_version))
    if event.status not in ("acknowledged", "in_progress"):
        raise InvalidTransition("%s 狀態不可進行人工分類" % event.status)
    if not _is_authorized_actor(actor):
        raise HumanConfirmationRequired("人工分類需已驗證授權情境（ActorContext）")
    return _replace_event(event, aggregate_version=event.aggregate_version + 1)


def _restore_persisted_event(values: Dict[str, Any]) -> SafetyEvent:
    """SQL adapter 專用：把已受資料庫約束保護的列還原為不可變事件快照。"""
    fields = SafetyEvent.__dataclass_fields__
    payload = {name: values.get(name) for name in fields}
    payload["evidence"] = ()
    with _internal_construction():
        return SafetyEvent(**payload)


def _replace_event(event: SafetyEvent, **changes: Any) -> SafetyEvent:
    """私有：僅供 apply_transition 內部使用。外部一律經 apply_transition，不得繞過樂觀鎖＋人工確認閘。"""
    data = dict(event.__dict__)
    data.update(changes)
    with _internal_construction():
        return SafetyEvent(**data)
