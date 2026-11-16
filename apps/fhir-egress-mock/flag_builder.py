"""PLATFORM-OP2 Phase 1 Slice A — 原生 safety 事件 → FHIR R4 Flag（pure function）。

- 僅做資料轉換、無 I/O、無外送
- 不帶原始座標流（紅線硬規矩）
- 不帶真實身分（subject 以 external_ref / opaque token 表示）
- 參考：HL7 FHIR R4 Flag、長照 ltc-location-event CodeSystem
"""
from __future__ import annotations

from typing import Final, Literal, TypedDict

# 父 intent 凍結的 4 條事件碼（Phase 1）
EventCode = Literal[
    "fall_suspected",
    "bed_exit",
    "zone_exit",
    "wander_out",
]

SUPPORTED_EVENT_CODES: Final[frozenset[str]] = frozenset(
    {"fall_suspected", "bed_exit", "zone_exit", "wander_out"}
)

# 碼對映：原生事件 → ltc-location-event CodeSystem code
_LTC_CODE_MAP: Final[dict[str, str]] = {
    "fall_suspected": "fall",
    "bed_exit": "bed-exit",
    "zone_exit": "zone-exit",
    "wander_out": "wander-out",
}

_LTC_CODESYSTEM_URL: Final[str] = (
    "https://terminology.ltc.example.org/CodeSystem/ltc-location-event"
)


class FhirFlag(TypedDict):
    """FHIR R4 Flag 資源（最小子集、僅 Phase 1 需要的欄位）。"""

    resourceType: Literal["Flag"]
    status: Literal["active"]
    category: list[dict]
    code: dict
    subject: dict
    period: dict
    meta: dict


class UnsupportedEventError(ValueError):
    """事件碼不在 Phase 1 支援清單內。"""


class IdentityLeakError(ValueError):
    """嘗試在 subject 傳入真實身分欄位（紅線被擋活證）。"""


class CoordinateLeakError(ValueError):
    """嘗試在輸入帶原始座標（紅線被擋活證）。"""


_FORBIDDEN_IDENTITY_KEYS: Final[frozenset[str]] = frozenset(
    {"display_name", "real_name", "name", "hn", "mrn", "id_number", "phone", "email"}
)


def _reject_coordinate_leak(payload: dict) -> None:
    """紅線：原生座標流不得進入本 builder。"""
    for leaked in ("lat", "lng", "latitude", "longitude", "gps", "coordinates"):
        if leaked in payload:
            raise CoordinateLeakError(
                f"coordinate leak: '{leaked}' is not allowed in Phase 1 flag input"
            )


def _reject_identity_leak(subject_ref: dict) -> None:
    """紅線：真實身分不得入 subject。"""
    for leaked in subject_ref.keys():
        if leaked in _FORBIDDEN_IDENTITY_KEYS:
            raise IdentityLeakError(
                f"identity leak: '{leaked}' forbidden in subject (use external_ref)"
            )


def build_fhir_flag(
    *,
    event_code: str,
    tenant_id: str,
    external_subject_ref: str,
    zone_ref: str,
    occurred_at: str,
    subject_meta: dict | None = None,
    extra_context: dict | None = None,
) -> FhirFlag:
    """把一筆原生 safety 事件轉成 FHIR R4 Flag（pure、無副作用）。

    - event_code：僅接受 SUPPORTED_EVENT_CODES 中的一條
    - tenant_id：租戶識別、不是真名
    - external_subject_ref：opaque token（例：asset:7b3a… / anon-subject:…）
    - zone_ref：樓層/區域代號、不是座標
    - occurred_at：ISO8601 時間字串
    - subject_meta：可選的 subject 附加欄位（必須不含真實身分鍵）
    - extra_context：預留、現階段不使用、必須不含原始座標鍵

    Raises:
        UnsupportedEventError: event_code 不在支援清單
        IdentityLeakError: subject_meta 帶真實身分欄位
        CoordinateLeakError: 任何輸入帶原始座標欄位
    """
    if event_code not in SUPPORTED_EVENT_CODES:
        raise UnsupportedEventError(
            f"event_code '{event_code}' not in Phase 1 supported set {sorted(SUPPORTED_EVENT_CODES)}"
        )

    subject_payload: dict = {"reference": external_subject_ref}
    if subject_meta:
        _reject_identity_leak(subject_meta)
        subject_payload["display"] = subject_meta.get("display", "")
    if extra_context:
        _reject_coordinate_leak(extra_context)

    ltc_code = _LTC_CODE_MAP[event_code]

    return FhirFlag(
        resourceType="Flag",
        status="active",
        category=[
            {
                "coding": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/flag-category",
                        "code": "safety",
                        "display": "Safety",
                    }
                ]
            }
        ],
        code={
            "coding": [
                {
                    "system": _LTC_CODESYSTEM_URL,
                    "code": ltc_code,
                    "display": event_code,
                }
            ],
            "text": event_code,
        },
        subject=subject_payload,
        period={"start": occurred_at},
        meta={
            "security": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/v3-Confidentiality",
                    "code": "R",
                    "display": "Restricted",
                }
            ],
            "tag": [
                {
                    "system": "https://location.platform/meta/tenant",
                    "code": tenant_id,
                },
                {
                    "system": "https://location.platform/meta/zone-ref",
                    "code": zone_ref,
                },
            ],
        },
    )
