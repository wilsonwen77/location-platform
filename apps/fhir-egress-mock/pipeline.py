"""OP-2 Phase 1 Slice D — 端到端對外送 pipeline（同意閘 + 構建 + 結構驗證）。

責任：把 consent_gate + flag_builder + validator 串成單一決策函式。
三個關卡任一個不過就擋下、回傳 (False, reason, None)。

保留 pure function 性質、無 I/O、無網路、無副作用。
Phase 2（對外真送）才會在這之後接 HTTP client 到真 FHIR server。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from consent_gate import check_consent
from consent_store import ConsentStore
from flag_builder import (
    CoordinateLeakError,
    IdentityLeakError,
    UnsupportedEventError,
    build_fhir_flag,
)
from validator import validate_fhir_flag


@dataclass(frozen=True)
class EgressDecision:
    """端到端外送決策結果。"""

    allowed: bool
    stage: str  # "consent" / "build" / "validate" / "ok"
    reason: str
    payload: dict | None  # 通過時帶 FHIR Flag、擋下時 None


def decide_egress(
    *,
    store: ConsentStore,
    tenant_id: str,
    external_subject_ref: str,
    event_code: str,
    zone_ref: str,
    occurred_at: str,
    subject_meta: dict | None = None,
    extra_context: dict | None = None,
) -> EgressDecision:
    """端到端 pipeline。任一關卡失敗就擋下。"""
    # 關卡 1：同意閘
    decision = check_consent(
        store=store,
        tenant_id=tenant_id,
        subject_ref=external_subject_ref,
        event_code=event_code,
        occurred_at=occurred_at,
    )
    if not decision.allowed:
        return EgressDecision(False, "consent", decision.reason, None)

    # 關卡 2：構建（可能 raise 真名/座標/不支援事件）
    try:
        flag = build_fhir_flag(
            event_code=event_code,
            tenant_id=tenant_id,
            external_subject_ref=external_subject_ref,
            zone_ref=zone_ref,
            occurred_at=occurred_at,
            subject_meta=subject_meta,
            extra_context=extra_context,
        )
    except (UnsupportedEventError, IdentityLeakError, CoordinateLeakError) as exc:
        return EgressDecision(False, "build", str(exc), None)

    # 關卡 3：結構驗證
    v_result = validate_fhir_flag(flag)
    if not v_result.valid:
        return EgressDecision(False, "validate", "|".join(v_result.errors), None)

    return EgressDecision(True, "ok", "ok", flag)
