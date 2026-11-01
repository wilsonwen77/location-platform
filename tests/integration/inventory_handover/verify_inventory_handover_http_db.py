#!/usr/bin/env python3
"""盤點／交接真 PostgreSQL + FastAPI 驗收：租戶隔離、權限與 If-Match 版本衝突。"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "apps" / "api-host" / "src"))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from api_host.main import create_app  # noqa: E402
from api_host.security import AuthConfig, NoRevocation, SingleKeySecrets, StaticAuthz, SystemClock  # noqa: E402
from modules.identity.issuer import IssuerConfig, LocalTestIssuer  # noqa: E402

PGURL = "postgresql://location:location_test_pw@127.0.0.1:5432/location"
CONTAINER = os.getenv("LOC_DB_CONTAINER", "location-platform-toolchain-smoke-db-1")
INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
PA = "a0000000-0000-0000-0000-0000000000a1"
PB = "b0000000-0000-0000-0000-0000000000b1"
PN = "a0000000-0000-0000-0000-0000000000a2"
P_TO = "a0000000-0000-0000-0000-0000000000a3"
SITE_A = "50000000-0000-0000-0000-0000000000a1"
SITE_B = "50000000-0000-0000-0000-0000000000b1"
ZONE_A = "51000000-0000-0000-0000-0000000000a1"
FLOOR_A = "52000000-0000-0000-0000-0000000000a1"
CTX_A = "c0000000-0000-0000-0000-0000000a0001"
CTX_B = "c0000000-0000-0000-0000-0000000b0001"
CTX_NONE = "c0000000-0000-0000-0000-0000000a0002"
CTX_TO = "c0000000-0000-0000-0000-0000000a0003"
ROLE_A = "d0000000-0000-0000-0000-0000000a0001"
ROLE_B = "d0000000-0000-0000-0000-0000000b0001"
ASSET_A = "53000000-0000-0000-0000-0000000000a1"


def sh(args, data=None):
    return subprocess.run(args, input=data, text=True, capture_output=True, encoding="utf-8")


def psql(sql: str):
    return sh(["docker", "exec", "-i", CONTAINER, "psql", PGURL, "-v", "ON_ERROR_STOP=1", "-f", "-"], sql)


def main() -> int:
    compose = ["docker", "compose", "-f", str(ROOT / "infra/compose/test.yml"), "--profile", "db"]
    up = sh(compose + ["up", "-d", "db"])
    if up.returncode != 0:
        print("INFRA-FAIL: " + up.stderr[-500:])
        return 2
    try:
        ready = False
        for _ in range(60):
            if sh(["docker", "exec", CONTAINER, "pg_isready", "-U", "location", "-d", "location"]).returncode == 0:
                ready = True
                break
            time.sleep(1)
        if not ready:
            print("INFRA-FAIL database not ready")
            return 2
        for _ in range(30):
            if psql("SELECT 1;").returncode == 0:
                break
            time.sleep(1)
        for migration in sorted((ROOT / "infra/migrations").glob("0*.sql")):
            result = psql(migration.read_text(encoding="utf-8"))
            if result.returncode != 0:
                print("INFRA-FAIL migration " + migration.name + ": " + result.stderr[-500:])
                return 2
        seed = f"""
INSERT INTO installations (id,code,display_name) VALUES ('{INST}','test','Test') ON CONFLICT DO NOTHING;
INSERT INTO tenants (id,installation_id,code,display_name) VALUES
 ('{TA}','{INST}','a','A'),('{TB}','{INST}','b','B') ON CONFLICT DO NOTHING;
INSERT INTO principals (id,installation_id,tenant_id,subject,display_name) VALUES
 ('{PA}','{INST}','{TA}','a','A'),('{PB}','{INST}','{TB}','b','B'),('{PN}','{INST}','{TA}','n','NoRole'),('{P_TO}','{INST}','{TA}','to','To') ON CONFLICT DO NOTHING;
INSERT INTO sites (id,installation_id,tenant_id,code,name) VALUES
 ('{SITE_A}','{INST}','{TA}','a','A'),('{SITE_B}','{INST}','{TB}','b','B') ON CONFLICT DO NOTHING;
INSERT INTO active_contexts (id,installation_id,tenant_id,principal_id,site_id) VALUES
 ('{CTX_A}','{INST}','{TA}','{PA}','{SITE_A}'),('{CTX_B}','{INST}','{TB}','{PB}','{SITE_B}'),('{CTX_NONE}','{INST}','{TA}','{PN}','{SITE_A}'),('{CTX_TO}','{INST}','{TA}','{P_TO}','{SITE_A}') ON CONFLICT DO NOTHING;
INSERT INTO floors (id,installation_id,tenant_id,site_id,code,name,level_number,scale_m_per_unit) VALUES
 ('{FLOOR_A}','{INST}','{TA}','{SITE_A}','1F','一樓',1,1) ON CONFLICT DO NOTHING;
INSERT INTO zones (id,installation_id,tenant_id,site_id,floor_id,code,name,zone_type,polygon_local) VALUES
 ('{ZONE_A}','{INST}','{TA}','{SITE_A}','{FLOOR_A}','A','A','normal',ST_GeomFromText('POLYGON((0 0,1 0,1 1,0 0))',0)) ON CONFLICT DO NOTHING;
INSERT INTO assets (id,installation_id,tenant_id,site_id,asset_type,asset_code,name) VALUES
 ('{ASSET_A}','{INST}','{TA}','{SITE_A}','equipment','A-1','Equipment A1') ON CONFLICT DO NOTHING;
INSERT INTO tenant_roles (id,installation_id,tenant_id,code,name) VALUES
 ('{ROLE_A}','{INST}','{TA}','manager','Manager'),('{ROLE_B}','{INST}','{TB}','manager','Manager') ON CONFLICT DO NOTHING;
INSERT INTO role_capability_grants (installation_id,tenant_id,role_id,capability_code) VALUES
 ('{INST}','{TA}','{ROLE_A}','inventory.session.manage'),('{INST}','{TA}','{ROLE_A}','inventory.session.execute'),('{INST}','{TA}','{ROLE_A}','inventory.discrepancy.review'),('{INST}','{TA}','{ROLE_A}','handover.record.manage'),
 ('{INST}','{TA}','{ROLE_A}','handover.record.execute'),
 ('{INST}','{TB}','{ROLE_B}','inventory.session.manage'),('{INST}','{TB}','{ROLE_B}','handover.record.manage') ON CONFLICT DO NOTHING;
INSERT INTO role_assignments (installation_id,tenant_id,principal_id,role_id,site_id) VALUES
 ('{INST}','{TA}','{PA}','{ROLE_A}','{SITE_A}'),('{INST}','{TA}','{P_TO}','{ROLE_A}','{SITE_A}'),('{INST}','{TB}','{PB}','{ROLE_B}','{SITE_B}') ON CONFLICT DO NOTHING;
"""
        seed_result = psql(seed)
        if seed_result.returncode != 0:
            print("INFRA-FAIL seed: " + seed_result.stderr[-1000:])
            return 2
        secret = b"inventory-handover-local-test-secret"
        iss, aud, kid = "https://local-test-issuer.location.test", "location-api", "inventory-key"
        common = dict(auth=AuthConfig(iss=iss, aud=aud, secret=secret, kid=kid), clock=SystemClock(),
                      secrets=SingleKeySecrets(secret, kid), revocation=NoRevocation(), authz=StaticAuthz(7))
        app = create_app(dsn="postgresql+psycopg2://location:location_test_pw@127.0.0.1:55432/location", **common)
        issuer = LocalTestIssuer(IssuerConfig(iss=iss, aud=aud, secret=secret, kid=kid), now_epoch=SystemClock().now_epoch)
        def headers(sub, ctx, tenant):
            return {"Authorization": "Bearer " + issuer.mint_access_token(sub=sub, sid="s"+sub[:3], jti="j"+sub[:3],
                installation_id=INST, brand_id="b", tenant_id=tenant, active_context_id=ctx,
                organization_id="o", membership_id="m"+sub[:3], authz_version=7)}
        ah, bh, nh = headers(PA, CTX_A, TA), headers(PB, CTX_B, TB), headers(PN, CTX_NONE, TA)
        to_h = headers(P_TO, CTX_TO, TA)
        client = TestClient(app, raise_server_exceptions=False)
        inventory_id = "61000000-0000-0000-0000-0000000000a1"
        handover_id = "62000000-0000-0000-0000-0000000000a1"
        inv_body = {"session_id": inventory_id, "code": "INV-A", "scope_zone_ids": [ZONE_A],
                    "cutoff_at": "2026-11-01T00:00:00+00:00", "created_at": "2026-11-01T00:00:00+00:00",
                    "active_assets": [[ASSET_A, ZONE_A]]}
        r = client.post("/v1/inventory/sessions", params={"site_id": SITE_A}, headers=ah, json=inv_body)
        assert r.status_code == 200, r.text
        r = client.post(f"/v1/inventory/sessions/{inventory_id}/start", params={"site_id": SITE_A}, headers={**ah, "If-Match": "1"},
                        json={"at": "2026-11-01T00:00:01+00:00"})
        assert r.status_code == 200, r.text
        r = client.post(f"/v1/inventory/sessions/{inventory_id}/items/{ASSET_A}/classify", params={"site_id": SITE_A}, headers={**ah, "If-Match": "2"},
                        json={"position": None, "stale_after_sec": 60})
        assert r.status_code == 200, r.text
        r = client.post(f"/v1/inventory/sessions/{inventory_id}/items/{ASSET_A}/review", params={"site_id": SITE_A}, headers={**ah, "If-Match": "3"},
                        json={"new_result": "missing", "note": "現場已確認不在原位", "reviewed_at": "2026-11-01T00:00:02+00:00"})
        assert r.status_code == 200, r.text
        r = client.post(f"/v1/inventory/sessions/{inventory_id}/review", params={"site_id": SITE_A}, headers={**ah, "If-Match": "4"}, json={})
        assert r.status_code == 200, r.text
        r = client.post(f"/v1/inventory/sessions/{inventory_id}/complete", params={"site_id": SITE_A}, headers={**ah, "If-Match": "5"},
                        json={"at": "2026-11-01T00:00:03+00:00"})
        assert r.status_code == 200, r.text
        r = client.get(f"/v1/inventory/sessions/{inventory_id}/export.csv", params={"site_id": SITE_A}, headers=ah)
        assert r.status_code == 200 and "asset_id" in r.text and "missing" in r.text, r.text
        assert client.get(f"/v1/inventory/sessions/{inventory_id}", params={"site_id": SITE_B}, headers=bh).status_code == 404
        assert client.post("/v1/inventory/sessions", params={"site_id": SITE_A}, headers=nh, json=inv_body).status_code == 403
        hand_body = {"handover_id": handover_id, "code": "H-A", "from_user_id": PA, "to_user_id": PB,
                     "shift_label": "day", "created_at": "2026-11-01T00:00:00+00:00"}
        # same-tenant recipient is required by production FK.
        hand_body["to_user_id"] = P_TO
        r = client.post("/v1/handovers", params={"site_id": SITE_A}, headers=ah, json=hand_body)
        assert r.status_code == 200, r.text
        r = client.post(f"/v1/handovers/{handover_id}/cancel", params={"site_id": SITE_A}, headers={**ah, "If-Match": "1"})
        assert r.status_code == 200, r.text
        r = client.post(f"/v1/handovers/{handover_id}/cancel", params={"site_id": SITE_A}, headers={**ah, "If-Match": "1"})
        assert r.status_code == 428, r.text
        accept_id = "62000000-0000-0000-0000-0000000000a2"
        accept_body = {**hand_body, "handover_id": accept_id, "code": "H-B"}
        r = client.post("/v1/handovers", params={"site_id": SITE_A}, headers=ah, json=accept_body)
        assert r.status_code == 200, r.text
        r = client.get(f"/v1/handovers/{accept_id}/export.csv", params={"site_id": SITE_A}, headers=ah)
        assert r.status_code == 200 and "handover_id" in r.text, r.text
        r = client.post(f"/v1/handovers/{accept_id}/submit", params={"site_id": SITE_A}, headers=ah, json={
            "items": [{"asset_id": ASSET_A, "condition_from": "ok", "return_state_snapshot": "unknown"}],
            "submitted_at": "2026-11-01T00:01:00+00:00", "expected_version": 1})
        assert r.status_code == 200, r.text
        r = client.post(f"/v1/handovers/{accept_id}/accept", params={"site_id": SITE_A}, headers=to_h, json={
            "receipts": {ASSET_A: {"condition_to": "damaged"}},
            "recompute_inputs": {ASSET_A: {"home_zone_id": ZONE_A, "position": None, "due_at": None, "stale_after_sec": 60}},
            "accepted_at": "2026-11-01T00:02:00+00:00", "expected_version": 2})
        assert r.status_code == 409, r.text
        r = client.post(f"/v1/handovers/{accept_id}/accept", params={"site_id": SITE_A}, headers=ah, json={
            "receipts": {ASSET_A: {"condition_to": "ok", "discrepancy_note": None}},
            "recompute_inputs": {ASSET_A: {"home_zone_id": ZONE_A, "position": None, "due_at": None, "stale_after_sec": 60}},
            "accepted_at": "2026-11-01T00:02:00+00:00", "expected_version": 2})
        assert r.status_code == 403, r.text
        r = client.post(f"/v1/handovers/{accept_id}/accept", params={"site_id": SITE_A}, headers=to_h, json={
            "receipts": {ASSET_A: {"condition_to": "ok"}},
            "recompute_inputs": {ASSET_A: {"home_zone_id": ZONE_A, "position": None, "due_at": None, "stale_after_sec": 60}},
            "accepted_at": "2026-11-01T00:02:00+00:00", "expected_version": 2})
        assert r.status_code == 200, r.text
        print("INVENTORY_HANDOVER_HTTP_DB_RESULT=10/10 PASS")
        return 0
    finally:
        sh(compose + ["down"])


if __name__ == "__main__":
    raise SystemExit(main())
