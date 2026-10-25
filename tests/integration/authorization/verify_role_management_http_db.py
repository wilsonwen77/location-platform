#!/usr/bin/env python3
"""角色範本→草稿→預覽→四眼核准→啟用→指派的真 HTTP＋PostgreSQL 驗證。"""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

for stream in ("stdout", "stderr"):
    try:
        getattr(sys, stream).reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MIG = ROOT / "infra" / "migrations"
TARGET = MIG / "0017_authorization_catalog.sql"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "apps" / "api-host" / "src"))

from fastapi.testclient import TestClient  # noqa: E402
from api_host.main import create_app  # noqa: E402
from api_host.security import AuthConfig, NoRevocation, StaticAuthz, SingleKeySecrets, SystemClock  # noqa: E402
from modules.identity.issuer import IssuerConfig, LocalTestIssuer  # noqa: E402

IMAGE = "postgis/postgis@sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
USER, DB, PW = "location", "location", "location_test_pw"
PORT = int(os.environ.get("LOC_AUTHZ_DB_PORT", "55441"))
ISS, AUD, KID, AUTHZ = "https://authz.test", "location-api", "authz-key", 7
SECRET = b"authorization-catalog-test-secret-not-production"
INST = "11111111-1111-1111-1111-111111111111"
TA, TB = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
ACTOR = "a0000000-0000-0000-0000-0000000000a1"
APPROVER = "a0000000-0000-0000-0000-0000000000a2"
TARGET_USER = "a0000000-0000-0000-0000-0000000000a3"
NO_ROLE = "a0000000-0000-0000-0000-0000000000a4"
SITE = "50000000-0000-0000-0000-0000000000a1"
CTX = {
    ACTOR: "c0000000-0000-0000-0000-0000000000a1",
    APPROVER: "c0000000-0000-0000-0000-0000000000a2",
    TARGET_USER: "c0000000-0000-0000-0000-0000000000a3",
    NO_ROLE: "c0000000-0000-0000-0000-0000000000a4",
}
ADMIN_ROLE = "d0000000-0000-0000-0000-0000000000a1"
APPROVER_ROLE = "d0000000-0000-0000-0000-0000000000a2"
SESSION_TARGET = "e0000000-0000-0000-0000-0000000000a3"
results = []


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, " :: " + detail if detail else ""), flush=True)


def finish():
    passed = sum(1 for _, ok, _ in results if ok)
    print("ROLE_HTTP_RESULT=%d/%d PASS failed=%d" % (passed, len(results), len(results) - passed))
    return 0 if passed == len(results) else 1


def sh(args, data=None, timeout=180):
    return subprocess.run(args, input=data, text=True, encoding="utf-8", errors="replace",
                          capture_output=True, timeout=timeout)


def psql(container, sql):
    return sh(["docker", "exec", "-i", container, "psql",
               f"postgresql://{USER}:{PW}@127.0.0.1:5432/{DB}",
               "-v", "ON_ERROR_STOP=1", "-f", "-"], data=sql)


def wait(container):
    for _ in range(60):
        r = sh(["docker", "exec", container, "psql",
                f"postgresql://{USER}:{PW}@127.0.0.1:5432/{DB}", "-tAc", "SELECT 1"])
        if r.returncode == 0 and r.stdout.strip() == "1":
            return True
        time.sleep(1)
    return False


def token(issuer, principal):
    return issuer.mint_access_token(
        sub=principal, sid="sid-" + principal[-4:], jti="jti-" + principal[-4:],
        installation_id=INST, brand_id="brand-1", tenant_id=TA,
        active_context_id=CTX[principal], organization_id="org-1",
        membership_id="mem-" + principal[-4:], authz_version=AUTHZ)


def main():
    if os.environ.get("LOC_AUTHZ_DEPENDENCY_FIXTURE") == "1":
        record("dependency: 0017 必須存在", False, "故意模擬缺檔")
        return finish()
    record("dependency: 0017 存在", TARGET.is_file(), TARGET.name)
    if not TARGET.is_file():
        return finish()
    container = "loc-authz-http-%d" % int(time.time())
    r = sh(["docker", "run", "-d", "--name", container, "-p", f"{PORT}:5432",
            "-e", f"POSTGRES_USER={USER}", "-e", f"POSTGRES_PASSWORD={PW}",
            "-e", f"POSTGRES_DB={DB}", IMAGE])
    if r.returncode:
        print("INFRA-FAIL " + r.stderr[-300:], file=sys.stderr)
        return 2
    try:
        if not wait(container):
            return 2
        for path in sorted(MIG.glob("0*.sql")):
            r = psql(container, path.read_text(encoding="utf-8"))
            if r.returncode:
                print("INFRA-FAIL migration %s: %s" % (path.name, r.stderr[-500:]), file=sys.stderr)
                return 2
        record("所有 migration 套用", True)
        caps = ["authorization.role.read", "authorization.role.manage",
                "authorization.role.approve", "authorization.role.activate",
                "authorization.role.assign", "facilities.building.read"]
        cap_sql = ",".join("('%s','%s','%s','%s')" % (INST, TA, ADMIN_ROLE, c) for c in caps)
        r = psql(container, f"""
INSERT INTO installations(id,code,display_name) VALUES ('{INST}','inst','I');
INSERT INTO tenants(id,installation_id,code,display_name) VALUES
 ('{TA}','{INST}','ta','A'),('{TB}','{INST}','tb','B');
INSERT INTO principals(id,installation_id,tenant_id,subject,display_name) VALUES
 ('{ACTOR}','{INST}','{TA}','actor','Actor'),('{APPROVER}','{INST}','{TA}','approver','Approver'),
 ('{TARGET_USER}','{INST}','{TA}','target','Target'),('{NO_ROLE}','{INST}','{TA}','none','No role');
INSERT INTO sites(id,installation_id,tenant_id,code,name) VALUES ('{SITE}','{INST}','{TA}','s1','Site 1');
INSERT INTO active_contexts(id,installation_id,tenant_id,principal_id,site_id) VALUES
 ('{CTX[ACTOR]}','{INST}','{TA}','{ACTOR}',NULL),
 ('{CTX[APPROVER]}','{INST}','{TA}','{APPROVER}',NULL),
 ('{CTX[TARGET_USER]}','{INST}','{TA}','{TARGET_USER}',NULL),
 ('{CTX[NO_ROLE]}','{INST}','{TA}','{NO_ROLE}',NULL);
INSERT INTO sessions(id,installation_id,tenant_id,principal_id,expires_at)
 VALUES ('{SESSION_TARGET}','{INST}','{TA}','{TARGET_USER}',now()+interval '1 day');
INSERT INTO tenant_roles(id,installation_id,tenant_id,code,name) VALUES
 ('{ADMIN_ROLE}','{INST}','{TA}','bootstrap_admin','Bootstrap Admin'),
 ('{APPROVER_ROLE}','{INST}','{TA}','bootstrap_approver','Bootstrap Approver');
INSERT INTO role_capability_grants(installation_id,tenant_id,role_id,capability_code) VALUES {cap_sql};
INSERT INTO role_capability_grants(installation_id,tenant_id,role_id,capability_code)
 VALUES ('{INST}','{TA}','{APPROVER_ROLE}','authorization.role.approve');
INSERT INTO role_assignments(installation_id,tenant_id,principal_id,role_id) VALUES
 ('{INST}','{TA}','{ACTOR}','{ADMIN_ROLE}'),('{INST}','{TA}','{APPROVER}','{APPROVER_ROLE}');
""")
        record("seed 管理者、核准者與目標使用者", r.returncode == 0, r.stderr[-200:] if r.returncode else "")
        if r.returncode:
            return finish()
        dsn = f"postgresql+psycopg2://{USER}:{PW}@127.0.0.1:{PORT}/{DB}"
        app = create_app(dsn=dsn, auth=AuthConfig(ISS, AUD, SECRET, KID), clock=SystemClock(),
                         secrets=SingleKeySecrets(SECRET, KID), revocation=NoRevocation(),
                         authz=StaticAuthz(AUTHZ))
        issuer = LocalTestIssuer(IssuerConfig(ISS, AUD, SECRET, KID), SystemClock().now_epoch)
        client = TestClient(app, raise_server_exceptions=False)
        headers = {p: {"Authorization": "Bearer " + token(issuer, p)} for p in CTX}

        if os.environ.get("LOC_AUTHZ_MUTATION_FIXTURE") == "1":
            from modules.authorization import role_application
            role_application.require_capability = lambda *args, **kwargs: None
            x = client.get("/v1/admin/role-templates", headers=headers[NO_ROLE])
            record("MUTATION 移除權限檢查仍應拒絕", x.status_code == 403,
                   "status=%s（預期此 fixture 失敗）" % x.status_code)
            return finish()

        x = client.get("/v1/admin/role-templates", headers=headers[NO_ROLE])
        record("DENY 無角色不可看範本", x.status_code == 403, "status=%s" % x.status_code)
        x = client.get("/v1/admin/role-templates", headers=headers[ACTOR])
        items = x.json().get("items", []) if x.status_code == 200 else []
        record("ALLOW 精確六套範本", x.status_code == 200 and len(items) == 6
               and next(i for i in items if i["code"] == "restricted_external")["capabilities"] == [],
               "status=%s count=%s" % (x.status_code, len(items)))

        body = {"tenant_id": TA, "role_code": "warehouse_viewer", "template_code": "auditor_viewer",
                "reason": "建立倉庫唯讀角色", "capabilities": ["facilities.building.read"],
                "scope": {"type": "tenant"}}
        create_headers = dict(headers[ACTOR], **{"Idempotency-Key": "role-revision-0001"})
        x = client.post("/v1/admin/tenant-roles", headers=create_headers, json=dict(body, tenant_id=TB))
        record("DENY 跨租戶建立角色", x.status_code == 403, "status=%s" % x.status_code)
        x = client.post("/v1/admin/tenant-roles", headers=create_headers, json=body)
        revision = x.json() if x.status_code == 201 else {}
        rid = revision.get("id", "")
        record("ALLOW 建立 DRAFT 與 content hash", x.status_code == 201 and revision.get("status") == "DRAFT"
               and len(revision.get("content_hash", "")) == 64, "status=%s" % x.status_code)
        x = client.post(f"/v1/admin/tenant-roles/{rid}:preview", headers=headers[ACTOR])
        preview = x.json() if x.status_code == 200 else {}
        record("升權預覽進入 PENDING_APPROVAL", x.status_code == 200
               and preview.get("status") == "PENDING_APPROVAL"
               and preview.get("added_capabilities") == ["facilities.building.read"], "status=%s" % x.status_code)
        approve = {"content_hash": revision.get("content_hash"), "decision": "approve", "reason": "第二人確認"}
        x = client.post(f"/v1/admin/tenant-roles/{rid}:approve", headers=headers[ACTOR], json=approve)
        record("DENY 提出者自批", x.status_code == 403, "status=%s" % x.status_code)
        x = client.post(f"/v1/admin/tenant-roles/{rid}:approve", headers=headers[APPROVER], json=approve)
        approved = x.json() if x.status_code == 200 else {}
        record("ALLOW 不同真人核准同一 hash", x.status_code == 200 and approved.get("status") == "APPROVED",
               "status=%s" % x.status_code)
        x = client.post(f"/v1/admin/tenant-roles/{rid}:activate",
                        headers=dict(headers[ACTOR], **{"If-Match": '"1"'}))
        record("DENY 舊 If-Match", x.status_code == 409, "status=%s" % x.status_code)
        x = client.post(f"/v1/admin/tenant-roles/{rid}:activate",
                        headers=dict(headers[ACTOR], **{"If-Match": '"%s"' % approved.get("row_version")}))
        record("ALLOW 啟用角色", x.status_code == 200 and x.json().get("status") == "ACTIVE",
               "status=%s" % x.status_code)
        assign_body = {"tenant_id": TA, "principal_id": TARGET_USER, "role_code": "warehouse_viewer",
                       "reason": "指派倉庫唯讀工作"}
        x = client.post("/v1/admin/role-assignments",
                        headers=dict(headers[ACTOR], **{"Idempotency-Key": "role-assignment-0001"}),
                        json=assign_body)
        assignment = x.json() if x.status_code == 201 else {}
        record("ALLOW 指派 ACTIVE 角色", x.status_code == 201 and assignment.get("status") == "active",
               "status=%s" % x.status_code)
        x = client.post("/v1/admin/role-assignments",
                        headers=dict(headers[ACTOR], **{"Idempotency-Key": "role-assignment-0001"}),
                        json=assign_body)
        record("ALLOW 同內容冪等重送回同一指派",
               x.status_code == 201 and x.json().get("id") == assignment.get("id"),
               "status=%s" % x.status_code)
        x = client.post("/v1/admin/role-assignments",
                        headers=dict(headers[ACTOR], **{"Idempotency-Key": "role-assignment-0001"}),
                        json=dict(assign_body, principal_id=NO_ROLE))
        record("DENY 同冪等鍵不同內容", x.status_code == 409
               and x.json().get("code") == "IDEMPOTENCY_PAYLOAD_MISMATCH", "status=%s" % x.status_code)
        q = psql(container, f"SELECT (revoked_at IS NOT NULL)::int FROM sessions WHERE id='{SESSION_TARGET}';")
        record("指派後目標 Session 標記撤銷",
               q.returncode == 0 and re.search(r"\n\s*1\s*\n", q.stdout) is not None,
               q.stdout.strip())
        x = client.post(f"/v1/admin/role-assignments/{assignment.get('id')}:revoke",
                        headers=headers[ACTOR], json={"reason": "工作結束撤銷角色"})
        record("ALLOW 撤銷角色指派", x.status_code == 200 and x.json().get("status") == "revoked",
               "status=%s" % x.status_code)
        audit = psql(container, "SELECT count(*) FROM audit_log WHERE action LIKE 'authorization.role.%';")
        match = re.search(r"\n\s*(\d+)\s*\n", audit.stdout)
        record("提案、核准、啟用、指派、撤銷都有 audit",
               audit.returncode == 0 and match is not None and int(match.group(1)) >= 5,
               audit.stdout.strip())

        blocked = psql(container, f"""
SET ROLE app_api; SET app.installation_id='{INST}'; SET app.tenant_id='{TA}'; SET app.user_id='{ACTOR}';
INSERT INTO tenant_role_revision_approvals(installation_id,tenant_id,revision_id,content_hash,approver_id,reason)
SELECT installation_id,tenant_id,id,content_hash,proposed_by,'故意違規' FROM tenant_role_revisions WHERE id='{rid}';
""")
        record("BLOCKED DB 擋提出者等於核准者", blocked.returncode != 0, "expected nonzero")
        return finish()
    finally:
        sh(["docker", "rm", "-f", container], timeout=30)


if __name__ == "__main__":
    raise SystemExit(main())
