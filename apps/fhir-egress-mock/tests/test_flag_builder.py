"""OP-2 Phase 1 Slice A — FHIR Flag builder 單元測試（含 4 條故意違規活證）。"""
from __future__ import annotations

import sys
from pathlib import Path

# apps/fhir-egress-mock 非 package on sys.path；加本目錄父層
_APP_ROOT = Path(__file__).resolve().parent.parent
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

import pytest  # noqa: E402

from flag_builder import (  # noqa: E402
    SUPPORTED_EVENT_CODES,
    CoordinateLeakError,
    IdentityLeakError,
    UnsupportedEventError,
    build_fhir_flag,
)


class TestSupportedEventCoverage:
    """4 條 Phase 1 支援事件碼全覆蓋、各自產出合法 Flag。"""

    @pytest.mark.parametrize(
        "event_code,expected_ltc_code",
        [
            ("fall_suspected", "fall"),
            ("bed_exit", "bed-exit"),
            ("zone_exit", "zone-exit"),
            ("wander_out", "wander-out"),
        ],
    )
    def test_each_event_builds_valid_flag(
        self, event_code: str, expected_ltc_code: str
    ) -> None:
        flag = build_fhir_flag(
            event_code=event_code,
            tenant_id="tenant-abc",
            external_subject_ref="asset:opaque-xyz",
            zone_ref="site-1/floor-2/zone-7",
            occurred_at="2026-11-17T18:30:00+08:00",
        )
        assert flag["resourceType"] == "Flag"
        assert flag["status"] == "active"
        # category
        assert flag["category"][0]["coding"][0]["code"] == "safety"
        # ltc code mapping
        assert flag["code"]["coding"][0]["code"] == expected_ltc_code
        assert flag["code"]["coding"][0]["display"] == event_code
        # subject reference, no real identity
        assert flag["subject"] == {"reference": "asset:opaque-xyz"}
        # period.start
        assert flag["period"]["start"] == "2026-11-17T18:30:00+08:00"
        # meta.security.Restricted
        assert flag["meta"]["security"][0]["code"] == "R"
        # meta.tag.tenant
        tags = {tag["system"]: tag["code"] for tag in flag["meta"]["tag"]}
        assert tags["https://location.platform/meta/tenant"] == "tenant-abc"
        assert tags["https://location.platform/meta/zone-ref"] == "site-1/floor-2/zone-7"

    def test_supported_set_exactly_four(self) -> None:
        assert SUPPORTED_EVENT_CODES == frozenset(
            {"fall_suspected", "bed_exit", "zone_exit", "wander_out"}
        )


class TestIntentionalViolations:
    """4 條故意違規活證（QF-02 M-level 要求、紅線 fail-closed）。"""

    def test_unsupported_event_code_rejected(self) -> None:
        with pytest.raises(UnsupportedEventError) as exc:
            build_fhir_flag(
                event_code="emergency_cardiac",  # 非 Phase 1 支援
                tenant_id="tenant-abc",
                external_subject_ref="asset:opaque-xyz",
                zone_ref="site-1",
                occurred_at="2026-11-17T18:30:00+08:00",
            )
        assert "emergency_cardiac" in str(exc.value)
        assert "Phase 1 supported set" in str(exc.value)

    def test_identity_leak_display_name_rejected(self) -> None:
        with pytest.raises(IdentityLeakError) as exc:
            build_fhir_flag(
                event_code="fall_suspected",
                tenant_id="tenant-abc",
                external_subject_ref="asset:opaque-xyz",
                zone_ref="site-1",
                occurred_at="2026-11-17T18:30:00+08:00",
                subject_meta={"display_name": "張三"},  # 紅線：真名外送
            )
        assert "identity leak" in str(exc.value)
        assert "display_name" in str(exc.value)

    def test_identity_leak_mrn_rejected(self) -> None:
        with pytest.raises(IdentityLeakError):
            build_fhir_flag(
                event_code="fall_suspected",
                tenant_id="tenant-abc",
                external_subject_ref="asset:opaque-xyz",
                zone_ref="site-1",
                occurred_at="2026-11-17T18:30:00+08:00",
                subject_meta={"mrn": "HN123456"},  # 紅線：醫療病歷號
            )

    def test_coordinate_leak_rejected(self) -> None:
        with pytest.raises(CoordinateLeakError) as exc:
            build_fhir_flag(
                event_code="fall_suspected",
                tenant_id="tenant-abc",
                external_subject_ref="asset:opaque-xyz",
                zone_ref="site-1",
                occurred_at="2026-11-17T18:30:00+08:00",
                extra_context={"lat": 25.0330, "lng": 121.5654},  # 紅線：原始座標
            )
        assert "coordinate leak" in str(exc.value)
