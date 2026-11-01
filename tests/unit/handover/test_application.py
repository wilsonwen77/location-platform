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
