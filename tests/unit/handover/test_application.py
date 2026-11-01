from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from modules.handover.application import create_shift_handover, handover_contract, parse_handover_request  # noqa: E402

USER_A = "10000000-0000-0000-0000-000000000001"
USER_B = "10000000-0000-0000-0000-000000000002"
handover = create_shift_handover(
    "10000000-0000-0000-0000-000000000003", "SHIFT-001", USER_A, USER_B,
    "早班→晚班", "2026-11-01T08:00:00Z"
)
assert handover.status == "draft"
assert handover.to_user_id == USER_B
assert handover_contract(handover)["row_version"] == 1
assert parse_handover_request({"handover_id": "a", "code": "c", "from_user_id": "a", "to_user_id": "b", "shift_label": "x", "created_at": "t"})["inventory_session_id"] is None
print("RESULT: handover application checks passed")
from modules.handover.application import parse_accept_request, parse_submit_request


def test_submit_request_builds_domain_items():
    parsed = parse_submit_request({
        "items": [{"asset_id": "11111111-1111-1111-1111-111111111111",
                   "condition_from": "ok", "return_state_snapshot": "unknown"}],
        "submitted_at": "2026-11-01T00:00:00+00:00", "expected_version": 1,
    })
    assert parsed["items"][0].asset_id.startswith("1111")


def test_accept_request_removes_caller_evaluated_at_and_builds_position():
    parsed = parse_accept_request({
        "receipts": {"11111111-1111-1111-1111-111111111111": {"condition_to": "ok"}},
        "recompute_inputs": {"11111111-1111-1111-1111-111111111111": {
            "home_zone_id": "22222222-2222-2222-2222-222222222222", "position": None,
            "evaluated_at": "caller-value", "due_at": None, "stale_after_sec": 60,
        }},
        "accepted_at": "2026-11-01T00:00:00+00:00", "expected_version": 1,
    })
    assert parsed["recompute_inputs"]["11111111-1111-1111-1111-111111111111"]["position"] is None
    assert "evaluated_at" not in parsed["recompute_inputs"]["11111111-1111-1111-1111-111111111111"]
