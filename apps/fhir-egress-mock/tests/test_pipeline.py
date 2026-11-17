"""OP-2 Phase 1 Slice D — 端到端 pipeline 測試（跨租戶活證 + 整組模組驗收）。"""
from __future__ import annotations

import sys
from pathlib import Path

_APP_ROOT = Path(__file__).resolve().parent.parent
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

import pytest  # noqa: E402

from consent_store import ConsentStore  # noqa: E402
from pipeline import decide_egress  # noqa: E402


def _bootstrapped_store() -> ConsentStore:
    """兩個租戶各一筆同意記錄。"""
    store = ConsentStore()
    store.grant(
        tenant_id="tenant-A",
        subject_ref="asset:resident-001",
        allowed_event_codes=frozenset({"fall_suspected", "bed_exit", "zone_exit", "wander_out"}),
        granted_at="2026-11-01T00:00:00+00:00",
    )
    store.grant(
        tenant_id="tenant-B",
        subject_ref="asset:resident-002",
        allowed_event_codes=frozenset({"fall_suspected"}),
        granted_at="2026-11-01T00:00:00+00:00",
    )
    return store


class TestHappyPath:
    def test_full_pipeline_passes_for_consented_event(self) -> None:
        store = _bootstrapped_store()
        result = decide_egress(
            store=store,
            tenant_id="tenant-A",
            external_subject_ref="asset:resident-001",
            event_code="fall_suspected",
            zone_ref="site-1/floor-2/zone-7",
            occurred_at="2026-11-18T04:30:00+00:00",
        )
        assert result.allowed is True
        assert result.stage == "ok"
        assert result.reason == "ok"
        assert result.payload is not None
        assert result.payload["resourceType"] == "Flag"
        assert result.payload["code"]["coding"][0]["code"] == "fall"


class TestCrossTenantBlocking:
    """跨租戶活證：關鍵 QF-18 模組驗收要求。"""

    def test_tenant_A_cannot_egress_tenant_B_subject(self) -> None:
        """A 公司不能送 B 公司主體的資料（B 的 asset:resident-002）。"""
        store = _bootstrapped_store()
        result = decide_egress(
            store=store,
            tenant_id="tenant-A",  # A 公司
            external_subject_ref="asset:resident-002",  # 但主體是 B 公司的
            event_code="fall_suspected",
            zone_ref="site-1",
            occurred_at="2026-11-18T04:30:00+00:00",
        )
        assert result.allowed is False
        assert result.stage == "consent"
        assert result.reason == "no_consent_record"
        assert result.payload is None

    def test_tenant_B_cannot_egress_tenant_A_subject(self) -> None:
        """B 公司不能送 A 公司主體的資料（對稱性）。"""
        store = _bootstrapped_store()
        result = decide_egress(
            store=store,
            tenant_id="tenant-B",
            external_subject_ref="asset:resident-001",  # A 公司的
            event_code="fall_suspected",
            zone_ref="site-1",
            occurred_at="2026-11-18T04:30:00+00:00",
        )
        assert result.allowed is False
        assert result.stage == "consent"
        assert result.reason == "no_consent_record"

    def test_tenant_B_cannot_egress_event_out_of_scope(self) -> None:
        """B 公司同意只含 fall_suspected、送 bed_exit 擋下。"""
        store = _bootstrapped_store()
        result = decide_egress(
            store=store,
            tenant_id="tenant-B",
            external_subject_ref="asset:resident-002",
            event_code="bed_exit",  # 不在 B 的 scope
            zone_ref="site-1",
            occurred_at="2026-11-18T04:30:00+00:00",
        )
        assert result.allowed is False
        assert result.stage == "consent"
        assert result.reason == "event_not_in_scope"


class TestBuildStageGuards:
    """構建階段守門：pipeline 不讓 flag_builder 的紅線漏出。"""

    def test_real_name_in_subject_meta_blocked_at_build(self) -> None:
        store = _bootstrapped_store()
        result = decide_egress(
            store=store,
            tenant_id="tenant-A",
            external_subject_ref="asset:resident-001",
            event_code="fall_suspected",
            zone_ref="site-1",
            occurred_at="2026-11-18T04:30:00+00:00",
            subject_meta={"display_name": "李四"},
        )
        assert result.allowed is False
        assert result.stage == "build"
        assert "identity leak" in result.reason

    def test_coordinate_in_extra_context_blocked_at_build(self) -> None:
        store = _bootstrapped_store()
        result = decide_egress(
            store=store,
            tenant_id="tenant-A",
            external_subject_ref="asset:resident-001",
            event_code="fall_suspected",
            zone_ref="site-1",
            occurred_at="2026-11-18T04:30:00+00:00",
            extra_context={"lat": 25.0330, "lng": 121.5654},
        )
        assert result.allowed is False
        assert result.stage == "build"
        assert "coordinate leak" in result.reason


class TestPhase1ModuleAcceptance:
    """Phase 1 整組模組驗收：4 個事件碼 × 多租戶，全部端到端綠。"""

    @pytest.mark.parametrize(
        "event_code",
        ["fall_suspected", "bed_exit", "zone_exit", "wander_out"],
    )
    def test_four_events_all_pass_for_tenant_a(self, event_code: str) -> None:
        store = _bootstrapped_store()
        result = decide_egress(
            store=store,
            tenant_id="tenant-A",
            external_subject_ref="asset:resident-001",
            event_code=event_code,
            zone_ref="site-1/floor-2",
            occurred_at="2026-11-18T04:30:00+00:00",
        )
        assert result.allowed is True, f"event {event_code} should pass but {result}"
        assert result.payload is not None
        assert result.payload["code"]["coding"][0]["display"] == event_code
