"""integration HTTP 邊界純輔助（PLATFORM-FHIR-EGRESS-GATEWAY）：領域例外 → (HTTP status, Problem code)。

比照 safety/ingestion 慣例（RFC7807 problem+json）。本卡不新增對外路由（live 接線另卡）；此處供 application 與測試重用。
"""
from __future__ import annotations

from typing import Tuple

from .fhir_flag import MappingUnavailable, PiiLeakBlocked, PurposeViolation, ValidationError


class ConsentRequired(Exception):
    """租戶未對該 scope 同意對外輸出（consent gate fail-closed）→ 403 CONSENT_REQUIRED。"""


# 順序：先特例後泛用。
_EXC_MAP = (
    (ConsentRequired, 403, "CONSENT_REQUIRED"),
    (PiiLeakBlocked, 422, "PII_LEAK_BLOCKED"),
    (PurposeViolation, 422, "PURPOSE_VIOLATION"),
    (MappingUnavailable, 422, "FHIR_MAPPING_UNAVAILABLE"),
    (ValidationError, 400, "VALIDATION_FAILED"),
)


def problem_for(exc: Exception) -> Tuple[int, str, str]:
    """映射已知例外為 (status, code, detail)；未知原樣擲出（由外層→500，不靜默吞）。"""
    for cls, status, code in _EXC_MAP:
        if isinstance(exc, cls):
            return status, code, str(exc)
    raise exc
