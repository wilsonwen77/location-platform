"""FHIR egress gateway 純映射層（PLATFORM-FHIR-EGRESS-GATEWAY phase1）。

原生 safety 事件 → FHIR R4 **Flag**（phase1 唯一資源；Location/Observation 屬 phase2 不做）。純標準庫、無 fhir.resources 依賴。
對齊三方 Contract B canonical（v0.1，b19e6dd6）phase1 Flag 語意：
  status=active；category=safety；code=<ltc-location-event code>；subject=opaque（asset_id/external_ref，由 hub 解析 Patient|Practitioner）；
  period=event time；detail=floor_id/zone_id（R4 Flag 無 detail 元素 → extension 承載 id 參照，非座標）；severity extension。

碼表＝長照權威 ltc-location-event CodeSystem（控制中樞 2026-10-30 提供，R-FHIR-CODE-RECONCILE 已消）：
  system=https://fhir.ltcs-ng.tw/CodeSystem/ltc-location-event
  sos→sos(critical)、fall_suspected→fall-suspected(critical)、immobility_suspected→immobility-suspected(warning)、geofence_exit→geofence-exit(warning)
  geofence_enter／dwell **無權威碼**→不在表→MappingUnavailable（R-FHIR-CODE-GAP：待 Contract B v1.1 新碼＋Wilson GO；**不捏碼、不產 Flag**）。

去敏紅線（Contract B redlines，硬守）：
- location 不持真名；subject 僅 opaque（asset_id→asset-ref system／external_ref→external-ref system，不同 system 供 hub 辨鍵種），無 display/literal reference。
- 絕不外送原始座標流：輸入事件遞迴掃禁用鍵（座標/真名鍵）即 PiiLeakBlocked；external_ref 須為 opaque token（拒空白/非 ASCII token，杜絕真名當值滲入）；輸出 Flag 遞迴掃無禁用鍵。
- category isolation：category=safety 專用。
驗證器（R-FHIR-VALIDATOR-NONOFFICIAL）：本機無 HL7 官方 validator；此為 R4 Flag 結構＋phase1 profile 嚴格驗證（固定 active／指定 system／opaque identifier／event time／floor-zone-severity extension 白名單），非官方全量驗證。
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any, Dict, List

LTC_CODE_SYSTEM = "https://fhir.ltcs-ng.tw/CodeSystem/ltc-location-event"
CATEGORY_SYSTEM = "https://fhir.ltcs-ng.tw/CodeSystem/ltc-location-event-category"
SEVERITY_EXT_URL = "https://ltcs-ng.tw/fhir/StructureDefinition/flag-severity"
ASSET_REF_SYSTEM = "https://federation.location-platform/fhir/sid/asset-ref"
EXTERNAL_REF_SYSTEM = "https://federation.location-platform/fhir/sid/external-ref"
FLOOR_EXT_URL = "https://federation.location-platform/fhir/StructureDefinition/location-floor"
ZONE_EXT_URL = "https://federation.location-platform/fhir/StructureDefinition/location-zone"

# phase1 事件 → (ltc-location-event code, 顯示文字, severity)。長照權威碼。
EVENT_CODE_MAP: Dict[str, tuple] = {
    "sos": ("sos", "SOS", "critical"),
    "fall_suspected": ("fall-suspected", "Fall suspected", "critical"),
    "immobility_suspected": ("immobility-suspected", "Prolonged immobility", "warning"),
    "geofence_exit": ("geofence-exit", "Geofence zone exit", "warning"),
    # PLATFORM-DISPATCH-EVENTS（長照權威人員調度段碼；subject=Practitioner 語意由 hub 解析）。
    "dispatch_available": ("dispatch-available", "Dispatch available", "info"),
    "dispatch_assigned": ("dispatch-assigned", "Dispatch assigned", "info"),
    "off_site": ("off-site", "Off site", "warning"),
}
# 無權威碼（R-FHIR-CODE-GAP、不捏碼、不產 Flag）：待 Contract B v1.1。
CODE_GAP_EVENT_TYPES = ("geofence_enter", "dwell")
# 人員調度事件：對外邊界硬性要求 purpose=dispatch_safety（緊態調度用途、非常態監控紅線）。
DISPATCH_EVENT_TYPES = ("dispatch_available", "dispatch_assigned", "off_site")
PURPOSE_DISPATCH_SAFETY = "dispatch_safety"

SEVERITIES = ("info", "warning", "critical")
FLAG_STATUSES = ("active", "inactive", "entered-in-error")
_ALLOWED_EXT_URLS = {FLOOR_EXT_URL, ZONE_EXT_URL, SEVERITY_EXT_URL}
_ALLOWED_SUBJECT_SYSTEMS = {ASSET_REF_SYSTEM, EXTERNAL_REF_SYSTEM}

# 座標鍵（輸入/輸出任一層級皆禁）。
_FORBIDDEN_COORD_KEYS = {
    "lat", "lon", "latitude", "longitude", "local_x", "local_y", "local_z",
    "coordinate", "coordinates", "geometry", "point", "position", "gps", "accuracy",
}
# 真名鍵：輸入禁得較廣（事件不該帶任何名）；輸出只禁硬性真名鍵，放行 FHIR 合法的 coding.display/text。
_NAME_KEYS_INPUT = {"name", "display", "display_name", "full_name", "patient_name", "person_name", "real_name"}
_NAME_KEYS_OUTPUT = {"display_name", "full_name", "patient_name", "person_name", "real_name"}
_FORBIDDEN_KEYS_INPUT = _FORBIDDEN_COORD_KEYS | _NAME_KEYS_INPUT
_FORBIDDEN_KEYS_OUTPUT = _FORBIDDEN_COORD_KEYS | _NAME_KEYS_OUTPUT
# external_ref opaque token：ASCII 字母數字＋少數符號、1..128、無空白/換行/非 ASCII（杜絕真名當值）。
# 用 fullmatch（非 ^...$）：Python `$` 會容忍結尾換行，'JohnSmith\n' 會漏放（Codex Critical）。
_OPAQUE_TOKEN_RX = re.compile(r"[A-Za-z0-9._:\-]{1,128}")


def _is_opaque(v: Any) -> bool:
    return isinstance(v, str) and _OPAQUE_TOKEN_RX.fullmatch(v) is not None


class ValidationError(Exception):
    """輸入結構/值不合法 → 400 VALIDATION_FAILED。"""


class MappingUnavailable(Exception):
    """event_type 無 phase1 權威對映碼 → 422 FHIR_MAPPING_UNAVAILABLE（不捏碼、不產 Flag）。"""


class PiiLeakBlocked(Exception):
    """去敏紅線：輸入帶座標/真名（任一層級）或 external_ref 非 opaque 或輸出含禁用鍵 → 阻擋（422 PII_LEAK_BLOCKED）。"""


class PurposeViolation(Exception):
    """用途紅線：人員調度事件對外必須 purpose=dispatch_safety（緊急調度、非常態監控）；缺/異 → 阻擋（422 PURPOSE_VIOLATION）。"""


def _is_uuid(v: Any) -> bool:
    if not isinstance(v, str):
        return False
    try:
        uuid.UUID(v)
        return True
    except ValueError:
        return False


def _iso_ok(v: Any) -> bool:
    if not isinstance(v, str) or len(v) < 11 or v[10] != "T":
        return False
    try:
        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return False
    return dt.tzinfo is not None and dt.utcoffset() is not None


def _forbidden_keys_anywhere(node: Any, forbidden: set) -> List[str]:
    """遞迴蒐集任一層級出現的禁用鍵。"""
    hits: List[str] = []

    def walk(n: Any) -> None:
        if isinstance(n, dict):
            for k, val in n.items():
                if isinstance(k, str) and k.lower() in forbidden:
                    hits.append(k)
                walk(val)
        elif isinstance(n, (list, tuple)):
            for item in n:
                walk(item)

    walk(node)
    return sorted(set(hits))


def map_event_to_flag(event: Dict[str, Any]) -> Dict[str, Any]:
    """原生 safety 事件（去敏投影）→ FHIR R4 Flag（dict）。含去敏閘＋權威碼對映；不合法/缺碼/夾帶 PII 即拒。"""
    if not isinstance(event, dict):
        raise ValidationError("event 必須是物件")
    # 紅線（輸入）：任一層級夾帶座標/真名鍵 → 擋。
    hit = _forbidden_keys_anywhere(event, _FORBIDDEN_KEYS_INPUT)
    if hit:
        raise PiiLeakBlocked("事件夾帶禁用鍵（座標/真名、含巢狀）: %s" % ",".join(hit))

    event_type = event.get("event_type")
    if not isinstance(event_type, str) or event_type == "":
        raise ValidationError("event_type 必填")
    if event_type not in EVENT_CODE_MAP:
        raise MappingUnavailable("event_type 無 phase1 權威碼: %r（geofence_enter/dwell 屬 R-FHIR-CODE-GAP，不捏碼）"
                                 % event_type)
    # 用途紅線（人員調度）：對外必須 purpose=dispatch_safety；缺或異（如常態追蹤）→ 擋，不得冒充緊急調度對外。
    if event_type in DISPATCH_EVENT_TYPES and event.get("purpose") != PURPOSE_DISPATCH_SAFETY:
        raise PurposeViolation("人員調度事件對外需 purpose=dispatch_safety（緊急調度、非常態監控）；得 %r"
                               % event.get("purpose"))
    code, code_text, severity = EVENT_CODE_MAP[event_type]

    subject_ref = event.get("subject_ref")
    external_ref = event.get("external_ref")
    # subject：external_ref 優先；不同 system URI 供 hub 辨鍵種（Codex Major：namespace 不混淆）。
    if isinstance(external_ref, str) and external_ref:
        if not _is_opaque(external_ref):
            raise PiiLeakBlocked("external_ref 非 opaque token（含空白/換行/非 ASCII，疑似真名）；拒出")
        subj_system, subj_value = EXTERNAL_REF_SYSTEM, external_ref
    elif _is_uuid(subject_ref):
        subj_system, subj_value = ASSET_REF_SYSTEM, subject_ref
    else:
        if subject_ref is not None:
            raise ValidationError("subject_ref 須為 UUID（asset_id）或省略")
        raise ValidationError("subject_ref 或 external_ref 至少一個必填（opaque 對象鍵）")

    occurred_at = event.get("occurred_at")
    if not _iso_ok(occurred_at):
        raise ValidationError("occurred_at 須為帶時區 ISO8601 date-time")
    floor_id = event.get("floor_id")
    zone_id = event.get("zone_id")
    if floor_id is not None and not _is_uuid(floor_id):
        raise ValidationError("floor_id 須為 UUID 或省略")
    if zone_id is not None and not _is_uuid(zone_id):
        raise ValidationError("zone_id 須為 UUID 或省略")

    exts: List[Dict[str, Any]] = [{"url": SEVERITY_EXT_URL, "valueString": severity}]
    if floor_id is not None:
        exts.append({"url": FLOOR_EXT_URL, "valueString": floor_id})
    if zone_id is not None:
        exts.append({"url": ZONE_EXT_URL, "valueString": zone_id})

    flag: Dict[str, Any] = {
        "resourceType": "Flag",
        "status": "active",
        "category": [{
            "coding": [{"system": CATEGORY_SYSTEM, "code": "safety", "display": "Location safety"}],
            "text": "safety",
        }],
        "code": {
            "coding": [{"system": LTC_CODE_SYSTEM, "code": code, "display": code_text}],
            "text": code_text,
        },
        "subject": {"identifier": {"system": subj_system, "value": subj_value}},
        "period": {"start": occurred_at},
        "extension": exts,
    }
    # 紅線（輸出）：遞迴掃無座標/硬性真名鍵（放行 FHIR 合法 coding.display/text；subject.display 另由 validator 禁）。
    out_hit = _forbidden_keys_anywhere(flag, _FORBIDDEN_KEYS_OUTPUT)
    if out_hit:
        raise PiiLeakBlocked("輸出 Flag 含禁用鍵: %s" % ",".join(out_hit))
    return flag


def validate_flag(flag: Dict[str, Any]) -> List[str]:
    """FHIR R4 Flag 結構＋phase1 profile **嚴格**驗證（非 HL7 官方 validator）。回錯誤清單（空＝通過）。

    phase1 profile：status 固定 active；category coding 須 system=CATEGORY_SYSTEM＋code=safety；code coding 須 system=LTC_CODE_SYSTEM＋
    非空 code；subject 僅 opaque identifier（system∈允許集＋value；禁 reference／display）；period.start 須合法 event time；
    extension 僅限 floor/zone/severity 白名單（floor/zone valueString=UUID、severity∈{info,warning,critical}）；無其他（含座標）extension。
    """
    errs: List[str] = []
    if not isinstance(flag, dict):
        return ["flag 必須是物件"]
    if flag.get("resourceType") != "Flag":
        errs.append("resourceType 必須為 'Flag'")
    if flag.get("status") != "active":
        errs.append("phase1 status 必須固定為 'active'")
    # category：須含 system=CATEGORY_SYSTEM 且 code=safety。
    cats = flag.get("category")
    if not (isinstance(cats, list) and any(
            isinstance(c, dict) and any(
                isinstance(cd, dict) and cd.get("system") == CATEGORY_SYSTEM and cd.get("code") == "safety"
                for cd in (c.get("coding") or []))
            for c in cats)):
        errs.append("category 須含 system=%s 且 code=safety" % CATEGORY_SYSTEM)
    # code：coding 須 system=LTC_CODE_SYSTEM＋非空 code。
    code = flag.get("code")
    if not (isinstance(code, dict) and isinstance(code.get("coding"), list) and len(code["coding"]) >= 1
            and all(isinstance(cd, dict) and cd.get("system") == LTC_CODE_SYSTEM and cd.get("code")
                    for cd in code["coding"])):
        errs.append("code.coding 須 system=%s 且含非空 code" % LTC_CODE_SYSTEM)
    # subject：僅 opaque identifier。以**鍵存在性**拒 reference/display（含空字串）＋拒額外鍵（如 name）；
    # identifier 僅 system/value，value 須 opaque（無空白/換行）。
    subj = flag.get("subject")
    if not isinstance(subj, dict):
        errs.append("subject 必備")
    else:
        if "reference" in subj:
            errs.append("subject 禁 reference 鍵（phase1 僅 opaque identifier）")
        if "display" in subj:
            errs.append("subject 禁 display 鍵（去敏：不帶真名）")
        if not set(subj.keys()) <= {"identifier", "type"}:
            errs.append("subject 僅允許 identifier(/type) 鍵；多餘鍵: %s"
                        % sorted(set(subj.keys()) - {"identifier", "type"}))
        ident = subj.get("identifier")
        if not isinstance(ident, dict):
            errs.append("subject.identifier 必備且為物件")
        else:
            if not set(ident.keys()) <= {"system", "value"}:
                errs.append("subject.identifier 僅允許 system/value 鍵；多餘鍵: %s"
                            % sorted(set(ident.keys()) - {"system", "value"}))
            if ident.get("system") not in _ALLOWED_SUBJECT_SYSTEMS:
                errs.append("subject.identifier.system 須 ∈ 允許集")
            if not _is_opaque(ident.get("value")):
                errs.append("subject.identifier.value 須為 opaque token（無空白/換行）")
    # period.start：合法 event time。
    period = flag.get("period")
    if not (isinstance(period, dict) and _iso_ok(period.get("start"))):
        errs.append("period.start 須為合法 ISO8601 event time")
    # extension：白名單。
    exts = flag.get("extension")
    if not isinstance(exts, list):
        errs.append("extension 須為陣列")
    else:
        for ext in exts:
            if not isinstance(ext, dict) or ext.get("url") not in _ALLOWED_EXT_URLS:
                errs.append("extension 僅限 floor/zone/severity 白名單: %r" % (ext.get("url") if isinstance(ext, dict) else ext))
                continue
            # 鍵集合嚴格：僅 url/valueString（拒夾帶 display/valueReference 等真名 payload）。
            if not set(ext.keys()) <= {"url", "valueString"}:
                errs.append("extension 僅允許 url/valueString 鍵；多餘鍵: %s"
                            % sorted(set(ext.keys()) - {"url", "valueString"}))
            url, val = ext["url"], ext.get("valueString")
            if url in (FLOOR_EXT_URL, ZONE_EXT_URL) and not _is_uuid(val):
                errs.append("%s valueString 須為 UUID" % url)
            if url == SEVERITY_EXT_URL and val not in SEVERITIES:
                errs.append("severity extension valueString 須 ∈ %s" % (SEVERITIES,))
    return errs


def to_json(flag: Dict[str, Any]) -> str:
    """確定性序列化（供傳輸/雜湊；不含座標/真名）。"""
    import json
    return json.dumps(flag, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
