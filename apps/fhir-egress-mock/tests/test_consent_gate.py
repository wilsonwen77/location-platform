"""OP-2 Phase 1 Slice B — 同意閘測試（含 5 條故意違規活證）。"""
from __future__ import annotations

import sys
from pathlib import Path

_APP_ROOT = Path(__file__).resolve().parent.parent
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

import pytest  # noqa: E402

from consent_gate import ConsentDenied, check_consent, enforce_consent  # noqa: E402
from consent_store import ConsentStore  # noqa: E402


def _store_with_grant() -> ConsentStore:
    store = ConsentStore()
    store.grant(
        tenant_id="tenant-A",
        subject_ref="asset:opaque-xyz",
        allowed_event_codes=frozenset({"fall_suspected", "bed_exit"}),
        granted_at="2026-11-01T00:00:00+00:00",
    )
    return store


class TestHappyPath:
    def test_allowed_event_within_scope_returns_allowed(self) -> None:
        store = _store_with_grant()
        decision = check_consent(
            store=store,
            tenant_id="tenant-A",
            subject_ref="asset:opaque-xyz",
            event_code="fall_suspected",
            occurred_at="2026-11-18T04:30:00+00:00",
        )
        assert decision.allowed is True
        assert decision.reason == "ok"

    def test_enforce_returns_record_on_allowed(self) -> None:
        store = _store_with_grant()
        record = enforce_consent(
            store=store,
            tenant_id="tenant-A",
            subject_ref="asset:opaque-xyz",
            event_code="bed_exit",
            occurred_at="2026-11-18T04:30:00+00:00",
        )
        assert record.tenant_id == "tenant-A"


class TestIntentionalViolations:
    """5 條故意違規活證（QF-02 M-level 要求）。"""

    def test_no_consent_record_denied(self) -> None:
        """沒同意記錄：denied + reason=no_consent_record。"""
        store = ConsentStore()  # 空
        decision = check_consent(
            store=store,
            tenant_id="tenant-A",
            subject_ref="asset:opaque-xyz",
            event_code="fall_suspected",
            occurred_at="2026-11-18T04:30:00+00:00",
        )
        assert decision.allowed is False
        assert decision.reason == "no_consent_record"
        with pytest.raises(ConsentDenied) as exc:
            enforce_consent(
                store=store,
                tenant_id="tenant-A",
                subject_ref="asset:opaque-xyz",
                event_code="fall_suspected",
                occurred_at="2026-11-18T04:30:00+00:00",
            )
        assert exc.value.reason == "no_consent_record"

    def test_cross_tenant_lookup_blocked(self) -> None:
        """A 公司給 asset:opaque-xyz 的同意、B 公司不能用。"""
        store = _store_with_grant()  # tenant-A 的
        decision = check_consent(
            store=store,
            tenant_id="tenant-B",  # 跨租戶
            subject_ref="asset:opaque-xyz",
            event_code="fall_suspected",
            occurred_at="2026-11-18T04:30:00+00:00",
        )
        assert decision.allowed is False
        assert decision.reason == "no_consent_record"  # lookup 階段就擋

    def test_event_not_in_scope_denied(self) -> None:
        """事件碼 zone_exit 不在 allowed_event_codes={fall_suspected, bed_exit}。"""
        store = _store_with_grant()
        decision = check_consent(
            store=store,
            tenant_id="tenant-A",
            subject_ref="asset:opaque-xyz",
            event_code="zone_exit",  # 不在 scope
            occurred_at="2026-11-18T04:30:00+00:00",
        )
        assert decision.allowed is False
        assert decision.reason == "event_not_in_scope"

    def test_occurred_before_grant_denied(self) -> None:
        """溯及既往：事件發生在同意生效之前。"""
        store = _store_with_grant()  # granted_at = 2026-11-01
        decision = check_consent(
            store=store,
            tenant_id="tenant-A",
            subject_ref="asset:opaque-xyz",
            event_code="fall_suspected",
            occurred_at="2026-10-31T23:59:59+00:00",  # 早於 granted_at
        )
        assert decision.allowed is False
        assert decision.reason == "occurred_before_grant"

    def test_consent_revoked_before_event(self) -> None:
        """同意已撤回、事件晚於撤回時間 → denied。"""
        store = _store_with_grant()
        store.revoke(
            tenant_id="tenant-A",
            subject_ref="asset:opaque-xyz",
            revoked_at="2026-11-15T00:00:00+00:00",
        )
        decision = check_consent(
            store=store,
            tenant_id="tenant-A",
            subject_ref="asset:opaque-xyz",
            event_code="fall_suspected",
            occurred_at="2026-11-18T04:30:00+00:00",  # 晚於 revoked
        )
        assert decision.allowed is False
        assert decision.reason == "consent_revoked"


class TestRevokeBehavior:
    def test_event_before_revoke_still_allowed(self) -> None:
        """事件在撤回前發生、仍應 allowed（歷史留存）。"""
        store = _store_with_grant()
        store.revoke(
            tenant_id="tenant-A",
            subject_ref="asset:opaque-xyz",
            revoked_at="2026-11-15T00:00:00+00:00",
        )
        decision = check_consent(
            store=store,
            tenant_id="tenant-A",
            subject_ref="asset:opaque-xyz",
            event_code="fall_suspected",
            occurred_at="2026-11-10T00:00:00+00:00",  # 早於 revoked
        )
        assert decision.allowed is True

    def test_revoke_nonexistent_is_noop(self) -> None:
        """撤回不存在的同意不會爆。"""
        store = ConsentStore()
        store.revoke(
            tenant_id="tenant-X",
            subject_ref="asset:nope",
            revoked_at="2026-11-18T00:00:00+00:00",
        )
        assert store.lookup(tenant_id="tenant-X", subject_ref="asset:nope") is None
