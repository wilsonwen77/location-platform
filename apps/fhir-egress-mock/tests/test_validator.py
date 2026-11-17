"""OP-2 Phase 1 Slice C — Flag validator 測試 + fixture 回歸測試（故意違規活證）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

_APP_ROOT = Path(__file__).resolve().parent.parent
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

import pytest  # noqa: E402

from flag_builder import build_fhir_flag  # noqa: E402
from validator import validate_fhir_flag  # noqa: E402

_FIXTURES_DIR = _APP_ROOT / "fixtures"


class TestFixturesValid:
    """4 條事件的 fixture JSON 都應通過 validator。"""

    @pytest.mark.parametrize(
        "fname,ltc_code",
        [
            ("flag_fall_suspected.json", "fall"),
            ("flag_bed_exit.json", "bed-exit"),
            ("flag_zone_exit.json", "zone-exit"),
            ("flag_wander_out.json", "wander-out"),
        ],
    )
    def test_fixture_passes_validator(self, fname: str, ltc_code: str) -> None:
        payload = json.loads((_FIXTURES_DIR / fname).read_text(encoding="utf-8"))
        result = validate_fhir_flag(payload)
        assert result.valid is True, f"fixture {fname} should pass but errors: {result.errors}"
        assert payload["code"]["coding"][0]["code"] == ltc_code


class TestBuilderValidatorIntegration:
    """flag_builder 產出的 Flag 必須通過 validator（防止 builder/validator 漂移）。"""

    @pytest.mark.parametrize(
        "event_code",
        ["fall_suspected", "bed_exit", "zone_exit", "wander_out"],
    )
    def test_built_flag_passes_validator(self, event_code: str) -> None:
        flag = build_fhir_flag(
            event_code=event_code,
            tenant_id="tenant-A",
            external_subject_ref="asset:opaque-xyz",
            zone_ref="site-1/floor-2",
            occurred_at="2026-11-18T04:30:00+08:00",
        )
        result = validate_fhir_flag(flag)
        assert result.valid is True, f"built flag for {event_code} fails: {result.errors}"


class TestIntentionalViolations:
    """5 條故意違規活證：validator 必須擋下格式有問題的 payload。"""

    def test_wrong_resource_type_rejected(self) -> None:
        result = validate_fhir_flag({"resourceType": "Observation"})
        assert result.valid is False
        assert "resourceType_not_Flag" in result.errors

    def test_subject_with_real_name_rejected(self) -> None:
        flag = _minimal_valid_flag()
        flag["subject"]["display_name"] = "張三"
        result = validate_fhir_flag(flag)
        assert result.valid is False
        assert any("subject_has_forbidden_key:display_name" in e for e in result.errors)

    def test_coordinate_leak_anywhere_rejected(self) -> None:
        flag = _minimal_valid_flag()
        flag["meta"]["tag"].append({"system": "x", "code": "y", "lat": 25.03})
        result = validate_fhir_flag(flag)
        assert result.valid is False
        assert any("coordinate_leak" in e for e in result.errors)

    def test_meta_security_missing_rejected(self) -> None:
        flag = _minimal_valid_flag()
        del flag["meta"]["security"]
        result = validate_fhir_flag(flag)
        assert result.valid is False
        assert "meta_security_missing" in result.errors

    def test_ltc_code_not_in_phase1_set_rejected(self) -> None:
        flag = _minimal_valid_flag()
        flag["code"]["coding"][0]["code"] = "cardiac-arrest"  # 不在 Phase 1
        result = validate_fhir_flag(flag)
        assert result.valid is False
        assert "code_not_in_phase1_set" in result.errors


def _minimal_valid_flag() -> dict:
    """產一份最小合法 Flag（用於 mutation test）。"""
    return {
        "resourceType": "Flag",
        "status": "active",
        "category": [
            {"coding": [{"system": "x", "code": "safety"}]}
        ],
        "code": {
            "coding": [
                {
                    "system": "https://terminology.ltc.example.org/CodeSystem/ltc-location-event",
                    "code": "fall",
                }
            ]
        },
        "subject": {"reference": "asset:opaque-xyz"},
        "period": {"start": "2026-11-18T04:30:00+08:00"},
        "meta": {
            "security": [{"system": "x", "code": "R"}],
            "tag": [
                {"system": "https://location.platform/meta/tenant", "code": "tenant-A"},
                {"system": "https://location.platform/meta/zone-ref", "code": "site-1"},
            ],
        },
    }
