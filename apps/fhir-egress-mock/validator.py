"""OP-2 Phase 1 Slice C — FHIR R4 Flag 結構驗證器（pure function）。

責任：檢查一筆 Flag dict 是否符合 Phase 1 期望結構、且紅線硬規矩無違反。
- resourceType / status / category / code / subject / period / meta 欄位齊全
- meta.security Restricted
- meta.tag 必含 tenant + zone-ref
- subject 不得帶真名、不得帶座標
- code.coding.code 是 Phase 1 支援的 4 條之一

本 validator 不做網路驗證、不呼叫真 FHIR server。Phase 2 會補 HAPI JPA 驗證。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final


@dataclass(frozen=True)
class ValidationResult:
    """驗證結果。"""

    valid: bool
    errors: tuple[str, ...]


_ALLOWED_LTC_CODES: Final[frozenset[str]] = frozenset(
    {"fall", "bed-exit", "zone-exit", "wander-out"}
)
_LTC_CODESYSTEM_URL: Final[str] = (
    "https://terminology.ltc.example.org/CodeSystem/ltc-location-event"
)
_FORBIDDEN_SUBJECT_KEYS: Final[frozenset[str]] = frozenset(
    {"display_name", "real_name", "name", "hn", "mrn", "id_number", "phone", "email"}
)
_FORBIDDEN_COORDINATE_KEYS: Final[frozenset[str]] = frozenset(
    {"lat", "lng", "latitude", "longitude", "gps", "coordinates"}
)


def validate_fhir_flag(payload: Any) -> ValidationResult:
    """純邏輯驗證、不 raise、回傳 (valid, errors)。"""
    errors: list[str] = []

    if not isinstance(payload, dict):
        return ValidationResult(False, ("root_not_dict",))

    # resourceType
    if payload.get("resourceType") != "Flag":
        errors.append("resourceType_not_Flag")
    if payload.get("status") != "active":
        errors.append("status_not_active")

    # category: safety
    categories = payload.get("category", [])
    if not isinstance(categories, list) or not categories:
        errors.append("category_missing")
    else:
        coding = categories[0].get("coding") if isinstance(categories[0], dict) else None
        if not coding or coding[0].get("code") != "safety":
            errors.append("category_not_safety")

    # code.coding 必須含 ltc code
    code = payload.get("code", {})
    code_coding = code.get("coding") if isinstance(code, dict) else None
    if not code_coding or not isinstance(code_coding, list):
        errors.append("code_coding_missing")
    else:
        ltc_entry = code_coding[0]
        if ltc_entry.get("system") != _LTC_CODESYSTEM_URL:
            errors.append("code_system_wrong")
        if ltc_entry.get("code") not in _ALLOWED_LTC_CODES:
            errors.append("code_not_in_phase1_set")

    # subject：只能有 reference / display；禁 real identity
    subject = payload.get("subject", {})
    if not isinstance(subject, dict):
        errors.append("subject_not_dict")
    else:
        if "reference" not in subject or not isinstance(subject["reference"], str):
            errors.append("subject_reference_missing")
        for forbidden in _FORBIDDEN_SUBJECT_KEYS:
            if forbidden in subject:
                errors.append(f"subject_has_forbidden_key:{forbidden}")

    # period.start
    period = payload.get("period", {})
    if not isinstance(period, dict) or "start" not in period:
        errors.append("period_start_missing")

    # meta.security R
    meta = payload.get("meta", {})
    if not isinstance(meta, dict):
        errors.append("meta_missing")
    else:
        security = meta.get("security", [])
        if not security or not isinstance(security, list):
            errors.append("meta_security_missing")
        else:
            if security[0].get("code") != "R":
                errors.append("meta_security_not_restricted")

        # meta.tag 含 tenant + zone-ref
        tags = meta.get("tag", [])
        if not isinstance(tags, list):
            errors.append("meta_tag_not_list")
        else:
            tag_systems = {
                tag.get("system") for tag in tags if isinstance(tag, dict)
            }
            if "https://location.platform/meta/tenant" not in tag_systems:
                errors.append("meta_tag_tenant_missing")
            if "https://location.platform/meta/zone-ref" not in tag_systems:
                errors.append("meta_tag_zone_ref_missing")

    # 整個 payload scan 禁座標 leak
    def _scan_for_coordinates(node: Any, path: str = "") -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key in _FORBIDDEN_COORDINATE_KEYS:
                    errors.append(f"coordinate_leak:{path}.{key}" if path else f"coordinate_leak:{key}")
                _scan_for_coordinates(value, f"{path}.{key}" if path else key)
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                _scan_for_coordinates(item, f"{path}[{idx}]")

    _scan_for_coordinates(payload)

    return ValidationResult(valid=(len(errors) == 0), errors=tuple(errors))
