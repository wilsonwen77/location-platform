"""OP-2 Phase 1 Slice B — 同意閘（fail-closed）。

責任：收到「要送出一筆 FHIR Flag」時、檢查 (tenant_id, subject_ref, event_code,
occurred_at) 是否符合有效同意記錄；否則擋下。

硬規矩（fail-closed）：
- 預設 denied、必須找到有效同意記錄才 allowed
- 跨租戶 lookup 會被擋（即使另一租戶有同主體的同意記錄）
- 同意記錄已撤回（revoked_at 在 occurred_at 之前）→ denied
- 事件碼不在 allowed_event_codes → denied
- occurred_at 在 granted_at 之前 → denied（溯及既往的同意不算）
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from consent_store import ConsentRecord, ConsentStore, _parse_iso


@dataclass(frozen=True)
class ConsentDecision:
    """同意閘判定結果。"""

    allowed: bool
    reason: str


class ConsentDenied(Exception):
    """同意閘擋下外送、攜帶被擋原因（故意違規活證用）。"""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


DenyReason = Literal[
    "no_consent_record",
    "consent_revoked",
    "event_not_in_scope",
    "occurred_before_grant",
    "cross_tenant_lookup_blocked",
]


def check_consent(
    *,
    store: ConsentStore,
    tenant_id: str,
    subject_ref: str,
    event_code: str,
    occurred_at: str,
) -> ConsentDecision:
    """依 fail-closed 規矩判定單筆外送是否允許。

    回傳 ConsentDecision（allowed + reason）、不 raise。
    """
    record = store.lookup(tenant_id=tenant_id, subject_ref=subject_ref)
    if record is None:
        return ConsentDecision(False, "no_consent_record")

    # 跨租戶守門：lookup 已依 (tenant_id, subject_ref) 配對、
    # 但再二次檢查 record.tenant_id 符合、防呆
    if record.tenant_id != tenant_id:
        return ConsentDecision(False, "cross_tenant_lookup_blocked")

    occurred_dt = _parse_iso(occurred_at)
    granted_dt = _parse_iso(record.granted_at)
    if occurred_dt < granted_dt:
        return ConsentDecision(False, "occurred_before_grant")

    if record.revoked_at is not None:
        revoked_dt = _parse_iso(record.revoked_at)
        if occurred_dt >= revoked_dt:
            return ConsentDecision(False, "consent_revoked")

    if event_code not in record.allowed_event_codes:
        return ConsentDecision(False, "event_not_in_scope")

    return ConsentDecision(True, "ok")


def enforce_consent(
    *,
    store: ConsentStore,
    tenant_id: str,
    subject_ref: str,
    event_code: str,
    occurred_at: str,
) -> ConsentRecord:
    """強制版：允許就回 ConsentRecord、不允許就 raise ConsentDenied（供活證用）。"""
    decision = check_consent(
        store=store,
        tenant_id=tenant_id,
        subject_ref=subject_ref,
        event_code=event_code,
        occurred_at=occurred_at,
    )
    if not decision.allowed:
        raise ConsentDenied(decision.reason)
    record = store.lookup(tenant_id=tenant_id, subject_ref=subject_ref)
    assert record is not None  # decision.allowed 已保證存在
    return record
