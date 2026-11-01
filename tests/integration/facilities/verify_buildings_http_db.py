#!/usr/bin/env python3
"""GET /v1/buildings 的最小真 HTTP＋PostgreSQL 驗證。"""
import os
import subprocess
import sys
import time
from pathlib import Path

for _stream in ("stdout", "stderr"):
    try:
        getattr(sys, _stream).reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

HERE = Path(__file__).resolve().parent
PLATFORM_ROOT = HERE.parents[2]
MIG_DIR = PLATFORM_ROOT / "infra" / "migrations"
TARGET_MIGRATIONS = (
    MIG_DIR / "0014_buildings_hierarchy.sql",
    MIG_DIR / "0015_authorization_runtime.sql",
    MIG_DIR / "0016_buildings_row_version.sql",
)
sys.path.insert(0, str(PLATFORM_ROOT))
sys.path.insert(0, str(PLATFORM_ROOT / "apps" / "api-host" / "src"))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from api_host.main import create_app  # noqa: E402
from api_host.security import AuthConfig, NoRevocation, StaticAuthz, SingleKeySecrets, SystemClock  # noqa: E402
from modules.identity.issuer import IssuerConfig, LocalTestIssuer  # noqa: E402

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"
HOST_PORT = int(os.environ.get("LOC_BUILDING_DB_PORT", "55439"))
ISS = "https://local-test-issuer.location.test"
AUD = "location-api"
SECRET = b"building-list-local-test-secret-DO-NOT-USE-IN-PROD"
KID = "building-list-key-1"
AUTHZ = 7

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
PA = "a0000000-0000-0000-0000-0000000000a1"
PB = "b0000000-0000-0000-0000-0000000000b1"
PN = "a0000000-0000-0000-0000-0000000000a2"
PR = "a0000000-0000-0000-0000-0000000000a3"
SITE_A1 = "50000000-0000-0000-0000-0000000000a1"
SITE_A2 = "50000000-0000-0000-0000-0000000000a2"
SITE_B1 = "50000000-0000-0000-0000-0000000000b1"
FLOOR_A1_2F = "52000000-0000-0000-0000-0000000000a1"
CTX_A_WIDE = "c0000000-0000-0000-0000-0000000a0001"
CTX_A_PIN = "c0000000-0000-0000-0000-0000000a0002"
CTX_B_WIDE = "c0000000-0000-0000-0000-0000000b0001"
CTX_A_NONE = "c0000000-0000-0000-0000-0000000a0003"
CTX_A_READ = "c0000000-0000-0000-0000-0000000a0004"
ROLE_A_MANAGER = "d0000000-0000-0000-0000-0000000a0001"
ROLE_A_READER = "d0000000-0000-0000-0000-0000000a0002"
ROLE_B_MANAGER = "d0000000-0000-0000-0000-0000000b0001"

results = []


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, " :: " + detail if detail else ""), flush=True)


def finish():
    passed = sum(1 for _, ok, _ in results if ok)
    failed = len(results) - passed
    print("BUILDINGS_HTTP_RESULT=%d/%d PASS failed=%d" % (passed, len(results), failed))
    return 0 if failed == 0 else 1


def sh(args, data=None, timeout=120):
    result = subprocess.run(args, input=data, text=True, encoding="utf-8", errors="replace",
                            capture_output=True, timeout=timeout)
    return result.returncode, result.stdout, result.stderr


def psql_script(container, body):
    return sh(["docker", "exec", "-i", container, "psql",
               "postgresql://%s:%s@127.0.0.1:5432/%s" % (PGUSER, PGPW, PGDB),
               "-v", "ON_ERROR_STOP=1", "-f", "-"], data=body)


def wait_ready(container):
    for _ in range(60):
        rc, out, _ = sh(["docker", "exec", container, "psql",
                         "postgresql://%s:%s@127.0.0.1:5432/%s" % (PGUSER, PGPW, PGDB),
                         "-tAc", "SELECT 1"])
        if rc == 0 and out.strip() == "1":
            return True
        time.sleep(1)
    return False


def token(issuer, sub, context, tenant):
    return issuer.mint_access_token(
        sub=sub, sid="s-" + context[-6:], jti="j-" + context[-6:], installation_id=INST,
        brand_id="brand-1", tenant_id=tenant, active_context_id=context,
        organization_id="org-1", membership_id="mem-" + sub[:6], authz_version=AUTHZ,
    )


def main():
    if os.environ.get("LOC_BUILDING_DEPENDENCY_FIXTURE") == "1":
        record("dependency: 0014..0016 必須存在", False, "故意模擬缺少 migration")
        return finish()
    migrations_ready = all(path.is_file() for path in TARGET_MIGRATIONS)
    record("dependency: migration 0014..0016 存在", migrations_ready,
           ",".join(path.name for path in TARGET_MIGRATIONS))
    if not migrations_ready:
        return finish()

    container = "loc-building-http-%d" % int(time.time())
    rc, _, err = sh(["docker", "run", "-d", "--name", container, "-p", "%d:5432" % HOST_PORT,
                     "-e", "POSTGRES_USER=%s" % PGUSER, "-e", "POSTGRES_PASSWORD=%s" % PGPW,
                     "-e", "POSTGRES_DB=%s" % PGDB, IMAGE])
    if rc != 0:
        print("INFRA-FAIL 無法啟動容器: " + err.strip(), file=sys.stderr)
        return 2
    try:
        if not wait_ready(container):
            print("INFRA-FAIL 容器未就緒", file=sys.stderr)
            return 2
        files = sorted(MIG_DIR.glob("0*.sql"))
        for path in files:
            rc, _, err = psql_script(container, path.read_text(encoding="utf-8"))
            if rc != 0:
                print("INFRA-FAIL migration %s: %s" % (path.name, err[-300:]), file=sys.stderr)
                return 2
        record("所有 migration 套用", all(path in files for path in TARGET_MIGRATIONS),
               "%d files" % len(files))

        rc, _, err = psql_script(container, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES
 ('{TA}','{INST}','tenantA','A'),('{TB}','{INST}','tenantB','B');
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name) VALUES
 ('{PA}','{INST}','{TA}','sub-A','Alice'),('{PB}','{INST}','{TB}','sub-B','Bob'),
 ('{PN}','{INST}','{TA}','sub-N','No Role'),('{PR}','{INST}','{TA}','sub-R','Read Only');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A1}','{INST}','{TA}','siteA1','Site A1'),
 ('{SITE_A2}','{INST}','{TA}','siteA2','Site A2'),
 ('{SITE_B1}','{INST}','{TB}','siteB1','Site B1');
INSERT INTO active_contexts (id, installation_id, tenant_id, principal_id, site_id) VALUES
 ('{CTX_A_WIDE}','{INST}','{TA}','{PA}',NULL),
 ('{CTX_A_PIN}','{INST}','{TA}','{PA}','{SITE_A1}'),
 ('{CTX_B_WIDE}','{INST}','{TB}','{PB}',NULL),
 ('{CTX_A_NONE}','{INST}','{TA}','{PN}',NULL),
 ('{CTX_A_READ}','{INST}','{TA}','{PR}','{SITE_A1}');
INSERT INTO tenant_roles (id, installation_id, tenant_id, code, name) VALUES
 ('{ROLE_A_MANAGER}','{INST}','{TA}','building_manager','Building Manager'),
 ('{ROLE_A_READER}','{INST}','{TA}','building_reader','Building Reader'),
 ('{ROLE_B_MANAGER}','{INST}','{TB}','building_manager','Building Manager');
INSERT INTO role_capability_grants (installation_id, tenant_id, role_id, capability_code) VALUES
 ('{INST}','{TA}','{ROLE_A_MANAGER}','facilities.building.read'),
 ('{INST}','{TA}','{ROLE_A_MANAGER}','facilities.building.manage'),
 ('{INST}','{TA}','{ROLE_A_READER}','facilities.building.read'),
 ('{INST}','{TB}','{ROLE_B_MANAGER}','facilities.building.read'),
 ('{INST}','{TB}','{ROLE_B_MANAGER}','facilities.building.manage');
INSERT INTO role_assignments (installation_id, tenant_id, principal_id, role_id, site_id) VALUES
 ('{INST}','{TA}','{PA}','{ROLE_A_MANAGER}',NULL),
 ('{INST}','{TA}','{PR}','{ROLE_A_READER}','{SITE_A1}'),
 ('{INST}','{TB}','{PB}','{ROLE_B_MANAGER}',NULL);
INSERT INTO buildings (installation_id, tenant_id, site_id, code, name, display_order, status) VALUES
 ('{INST}','{TA}','{SITE_A1}','B','Building B',20,'active'),
 ('{INST}','{TA}','{SITE_A1}','A','Building A',10,'active'),
 ('{INST}','{TA}','{SITE_A1}','OLD','Old Building',5,'inactive'),
 ('{INST}','{TA}','{SITE_A2}','A2','Building A2',1,'active'),
 ('{INST}','{TB}','{SITE_B1}','B1','Building B1',1,'active');
INSERT INTO floors (id, installation_id, tenant_id, site_id, code, name, level_number, scale_m_per_unit)
VALUES ('{FLOOR_A1_2F}','{INST}','{TA}','{SITE_A1}','2F','二樓',2,1.0);
INSERT INTO zones (installation_id, tenant_id, site_id, floor_id, code, name, zone_type, polygon_local)
VALUES ('{INST}','{TA}','{SITE_A1}','{FLOOR_A1_2F}','LAB','實驗室','normal',
        ST_GeomFromText('POLYGON((0 0,10 0,10 8,0 0))',0));
""")
        record("seed 兩租戶、權限角色、三站點、五大樓", rc == 0,
               err[-160:] if rc != 0 else "")
        if rc != 0:
            return finish()

        dsn = "postgresql+psycopg2://%s:%s@127.0.0.1:%d/%s" % (PGUSER, PGPW, HOST_PORT, PGDB)
        app = create_app(
            dsn=dsn, auth=AuthConfig(iss=ISS, aud=AUD, secret=SECRET, kid=KID),
            clock=SystemClock(), secrets=SingleKeySecrets(SECRET, KID),
            revocation=NoRevocation(), authz=StaticAuthz(AUTHZ),
        )
        with app.state.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        issuer = LocalTestIssuer(IssuerConfig(iss=ISS, aud=AUD, secret=SECRET, kid=KID),
                                 now_epoch=SystemClock().now_epoch)
        client = TestClient(app, raise_server_exceptions=False)
        ah = {"Authorization": "Bearer " + token(issuer, PA, CTX_A_WIDE, TA)}
        apin = {"Authorization": "Bearer " + token(issuer, PA, CTX_A_PIN, TA)}
        bh = {"Authorization": "Bearer " + token(issuer, PB, CTX_B_WIDE, TB)}
        nh = {"Authorization": "Bearer " + token(issuer, PN, CTX_A_NONE, TA)}
        rh = {"Authorization": "Bearer " + token(issuer, PR, CTX_A_READ, TA)}

        if os.environ.get("LOC_BUILDING_MUTATION_FIXTURE") == "1":
            from api_host import routes_resources  # noqa: E402
            routes_resources.require_capability = lambda *args, **kwargs: None
            r = client.get("/v1/buildings?site_id=" + SITE_A1, headers=nh)
            record("MUTATION 移除權限檢查後仍應拒絕", r.status_code == 403,
                   "status=%s（預期此 fixture 失敗，證明測試能抓到漏權限）" % r.status_code)
            return finish()

        r = client.get("/v1/buildings?site_id=" + SITE_A1)
        record("DENY 未登入 → 401", r.status_code == 401, "status=%s" % r.status_code)

        r = client.get("/v1/buildings?site_id=bad", headers=ah)
        record("DENY 非 UUID → 400", r.status_code == 400 and r.json().get("code") == "VALIDATION_FAILED",
               "status=%s" % r.status_code)

        r = client.get("/v1/buildings", headers=rh)
        record("DENY 缺 site_id 一律 → 400",
               r.status_code == 400 and r.json().get("code") == "VALIDATION_FAILED",
               "status=%s" % r.status_code)

        r = client.get("/v1/buildings?site_id=" + SITE_A1, headers=nh)
        record("DENY 無角色 → 403 PERMISSION_DENIED",
               r.status_code == 403 and r.json().get("code") == "PERMISSION_DENIED",
               "status=%s code=%s" % (r.status_code, r.json().get("code")))

        r = client.get("/v1/buildings?site_id=" + SITE_A2, headers=rh)
        record("DENY A1 唯讀角色查 A2 → 403",
               r.status_code == 403 and r.json().get("code") == "PERMISSION_DENIED",
               "status=%s" % r.status_code)

        r = client.get("/v1/buildings?site_id=" + SITE_A2, headers=apin)
        record("DENY pinned A1 查 A2 → 403", r.status_code == 403 and r.json().get("code") == "SITE_SCOPE_DENIED",
               "status=%s" % r.status_code)

        r = client.get("/v1/buildings?site_id=" + SITE_A1, headers=ah)
        items = r.json().get("items", []) if r.status_code == 200 else []
        record("ALLOW A1 清單依 display_order/code 排序",
               r.status_code == 200 and [item.get("code") for item in items] == ["OLD", "A", "B"],
               "status=%s codes=%s" % (r.status_code, [item.get("code") for item in items]))

        r = client.get("/v1/floors/geometry?site_id=" + SITE_A1)
        record("DENY 樓層幾何未登入 → 401", r.status_code == 401, "status=%s" % r.status_code)

        r = client.get("/v1/floors/geometry?site_id=%s&floor_id=%s" % (SITE_A1, FLOOR_A1_2F), headers=ah)
        floors = r.json().get("items", []) if r.status_code == 200 else []
        record("ALLOW 樓層幾何回傳區域與尺寸",
               r.status_code == 200 and len(floors) == 1 and floors[0].get("floor_id") == FLOOR_A1_2F
               and floors[0].get("zones", [{}])[0].get("code") == "LAB"
               and floors[0].get("width_m") == 10.0 and floors[0].get("height_m") == 8.0,
               "status=%s floors=%s" % (r.status_code, len(floors)))

        r = client.get("/v1/floors/geometry?site_id=" + SITE_A2, headers=apin)
        record("DENY 樓層幾何跨站 → 403", r.status_code == 403,
               "status=%s code=%s" % (r.status_code, r.json().get("code")))

        r = client.get("/v1/buildings?site_id=%s&status=active" % SITE_A1, headers=ah)
        items = r.json().get("items", []) if r.status_code == 200 else []
        record("ALLOW status=active 過濾", r.status_code == 200 and [x.get("code") for x in items] == ["A", "B"],
               "status=%s" % r.status_code)

        r = client.get("/v1/buildings?site_id=" + SITE_A1, headers=rh)
        record("ALLOW A1 唯讀角色可查詢", r.status_code == 200, "status=%s" % r.status_code)

        create_body = {"site_id": SITE_A1, "code": "NEW", "name": "New Building", "display_order": 30}
        r = client.post("/v1/buildings", headers=rh, json=create_body)
        record("DENY 唯讀角色不可新增",
               r.status_code == 403 and r.json().get("code") == "PERMISSION_DENIED",
               "status=%s" % r.status_code)

        r = client.post("/v1/buildings", headers=ah, json=create_body)
        created = r.json() if r.status_code == 201 else {}
        new_id = created.get("id", "")
        record("ALLOW 管理角色新增大樓",
               r.status_code == 201 and created.get("row_version") == 1
               and r.headers.get("Location") == "/v1/buildings/" + new_id,
               "status=%s id=%s" % (r.status_code, new_id))

        r = client.post("/v1/buildings", headers=ah, json=create_body)
        record("DENY 同站點重複 code → 409",
               r.status_code == 409 and r.json().get("code") == "BUILDING_CODE_CONFLICT",
               "status=%s" % r.status_code)

        injected = dict(create_body, code="INJECT", tenant_id=TB)
        r = client.post("/v1/buildings", headers=ah, json=injected)
        record("DENY body 注入 tenant_id → 400",
               r.status_code == 400 and r.json().get("code") == "VALIDATION_FAILED",
               "status=%s" % r.status_code)

        r = client.patch("/v1/buildings/%s?site_id=%s" % (new_id, SITE_A1),
                         headers=ah, json={"name": "Renamed"})
        record("DENY 缺 If-Match → 428", r.status_code == 428, "status=%s" % r.status_code)

        bare_headers = dict(ah, **{"If-Match": "1"})
        r = client.patch("/v1/buildings/%s?site_id=%s" % (new_id, SITE_A1),
                         headers=bare_headers, json={"name": "Renamed"})
        record("DENY 未加雙引號的 If-Match → 428", r.status_code == 428,
               "status=%s" % r.status_code)

        wrong_headers = dict(ah, **{"If-Match": '"9"'})
        r = client.patch("/v1/buildings/%s?site_id=%s" % (new_id, SITE_A1),
                         headers=wrong_headers, json={"name": "Renamed"})
        record("DENY 不相符的未來版本 → 428", r.status_code == 428, "status=%s" % r.status_code)

        patch_headers = dict(ah, **{"If-Match": '"1"'})
        r = client.patch("/v1/buildings/%s?site_id=%s" % (new_id, SITE_A1),
                         headers=patch_headers, json={"name": "Renamed"})
        record("ALLOW 修改後版本 +1",
               r.status_code == 200 and r.json().get("name") == "Renamed"
               and r.json().get("row_version") == 2, "status=%s" % r.status_code)

        stale_headers = dict(ah, **{"If-Match": '"1"'})
        r = client.patch("/v1/buildings/%s?site_id=%s" % (new_id, SITE_A1),
                         headers=stale_headers, json={"name": "Stale Writer"})
        record("DENY 更新後重送舊版本 → 428（真的 stale writer）",
               r.status_code == 428 and r.json().get("code") == "AGGREGATE_VERSION_CONFLICT",
               "status=%s code=%s" % (r.status_code, r.json().get("code")))

        patch_headers = dict(ah, **{"If-Match": '"2"'})
        r = client.patch("/v1/buildings/%s?site_id=%s" % (new_id, SITE_A1),
                         headers=patch_headers, json={"status": "inactive"})
        record("ALLOW 停用而非刪除",
               r.status_code == 200 and r.json().get("status") == "inactive"
               and r.json().get("row_version") == 3, "status=%s" % r.status_code)

        r_a2 = client.get("/v1/buildings?site_id=" + SITE_A2, headers=ah)
        a2_id = r_a2.json().get("items", [{}])[0].get("id", "") if r_a2.status_code == 200 else ""
        patch_headers = dict(ah, **{"If-Match": '"1"'})
        r = client.patch("/v1/buildings/%s?site_id=%s" % (a2_id, SITE_A1),
                         headers=patch_headers, json={"name": "Wrong Scope"})
        record("DENY 用 A1 權限代改 A2 資源 → 404",
               r.status_code == 404 and r.json().get("code") == "NOT_FOUND",
               "status=%s" % r.status_code)

        r = client.get("/v1/buildings?site_id=" + SITE_B1, headers=bh)
        items = r.json().get("items", []) if r.status_code == 200 else []
        record("ISOLATION B 只見 B1", r.status_code == 200 and [x.get("code") for x in items] == ["B1"],
               "status=%s" % r.status_code)

        r = client.get("/v1/buildings?site_id=" + SITE_B1, headers=ah)
        record("DENY A 查 B 站點 → 403 SITE_SCOPE_DENIED",
               r.status_code == 403 and r.json().get("code") == "SITE_SCOPE_DENIED",
               "status=%s code=%s" % (r.status_code, r.json().get("code")))

        rc, _, err = psql_script(container, f"""
UPDATE role_assignments SET status='revoked'
WHERE tenant_id='{TA}' AND principal_id='{PR}' AND role_id='{ROLE_A_READER}';
""")
        r = client.get("/v1/buildings?site_id=" + SITE_A1, headers=rh)
        record("DENY 角色撤銷立即生效",
               rc == 0 and r.status_code == 403 and r.json().get("code") == "PERMISSION_DENIED",
               err[-100:] if rc != 0 else "status=%s" % r.status_code)
        return finish()
    finally:
        sh(["docker", "rm", "-f", container], timeout=30)


if __name__ == "__main__":
    raise SystemExit(main())
