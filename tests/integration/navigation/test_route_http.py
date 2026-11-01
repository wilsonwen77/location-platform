from contextlib import contextmanager
from pathlib import Path
import sys
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps" / "api-host" / "src"))
sys.path.insert(0, str(ROOT))

from api_host import routes_navigation  # noqa: E402


@contextmanager
def fake_context(_engine, _principal):
    yield object()


def fake_principal():
    return SimpleNamespace(user_id="10000000-0000-0000-0000-000000000002")


def fake_capability(*_args, **_kwargs):
    return None


routes_navigation.db.request_context = fake_context
routes_navigation.require_capability = fake_capability
app = FastAPI()
app.state.engine = object()
routes_navigation.register_navigation_routes(app, fake_principal)

client = TestClient(app)
site_id = "10000000-0000-0000-0000-000000000001"
response = client.post(f"/v1/navigation/route?site_id={site_id}", json={
    "start": {"floor_id": "2F", "x": 1, "y": 2},
    "destination": {"floor_id": "2F", "x": 8, "y": 9},
})
assert response.status_code == 200, response.text
payload = response.json()
assert payload["status"] == "preview"
assert payload["accuracy_claim"].startswith("非 turn-by-turn")

bad_site = client.post("/v1/navigation/route?site_id=not-a-uuid", json={})
assert bad_site.status_code == 400
assert bad_site.json()["code"] == "NAVIGATION_INVALID_REQUEST"

bad_start = client.post(f"/v1/navigation/route?site_id={site_id}", json={
    "destination": {"floor_id": "2F", "x": 8, "y": 9},
})
assert bad_start.status_code == 422
assert bad_start.json()["code"] == "NAVIGATION_POSITION_UNKNOWN"

print("RESULT: navigation HTTP contract checks passed")
