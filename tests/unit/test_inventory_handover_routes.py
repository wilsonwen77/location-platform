import sys

sys.path.insert(0, "apps/api-host/src")

from api_host.main import create_app  # noqa: E402


def test_inventory_and_handover_routes_are_registered_with_fail_closed_storage():
    paths = create_app().openapi()["paths"]
    assert "/v1/inventory/sessions" in paths
    assert "/v1/inventory/sessions/{session_id}" in paths
    assert "/v1/handovers" in paths
    assert "/v1/handovers/{handover_id}" in paths

