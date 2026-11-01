from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from modules.inventory.application import parse_count_request, session_contract, start_count  # noqa: E402

SITE = "10000000-0000-0000-0000-000000000001"
ZONE = "10000000-0000-0000-0000-000000000002"
ASSET = "10000000-0000-0000-0000-000000000003"
session = start_count(
    "10000000-0000-0000-0000-000000000004", "COUNT-001", [ZONE],
    "2026-11-01T08:00:00Z", "2026-11-01T08:05:00Z", [(ASSET, ZONE)]
)
assert session.status == "draft"
assert session.items[0].asset_id == ASSET
assert session_contract(session)["items"][0]["result"] == "pending"
assert parse_count_request({"session_id": "s", "code": "c", "scope_zone_ids": [], "cutoff_at": "t", "created_at": "t"})["active_assets"] == []
try:
    parse_count_request({})
except ValueError:
    pass
else:
    raise AssertionError("incomplete count request must fail")
print("RESULT: inventory application checks passed")
