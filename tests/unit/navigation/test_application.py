from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from modules.navigation.application import plan_route


result = plan_route(site_id="site-a", body={
    "start": {"floor_id": "2F", "x": 1, "y": 2},
    "destination": {"floor_id": "2F", "x": 8, "y": 9},
})
assert result["status"] == "preview"
assert result["accuracy_claim"].startswith("非 turn-by-turn")
assert result["segments"][0]["floor_id"] == "2F"

try:
    plan_route(site_id="site-a", body={"destination": {"floor_id": "2F", "x": 1, "y": 2}})
except Exception as exc:  # noqa: BLE001
    assert getattr(exc, "code", "") == "NAVIGATION_POSITION_UNKNOWN"
else:
    raise AssertionError("missing start must fail")

print("RESULT: navigation application checks passed")
