#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T05 Facilities(sites)/Assets CRUD HTTP 整合測試（FastAPI /v1/sites、/v1/assets）。

延續 T04 verify_auth_http.py 模式：固定 digest postgis 容器（-p 映射 host port）、套 0001-0007、
seed 兩租戶兩站點、starlette TestClient 實跑真實鏈：
  HTTP Bearer → auth 依賴 → 驗證器 → per-request SET LOCAL app.*（含由 DB 權威 ActiveContext 衍生的 site_ids）
  → FORCE RLS → facilities/assets application 用例 → 契約回應結構（Base_Site/Base_Asset/AssetPage/AssetDetail）。

承重重點（T05 鐵則）：tenant/site 一律由 token 單一 ActiveContext 情境決定、絕不採信 request body。
退出碼：全 PASS=0；任一 FAIL 或基礎設施問題=非零（fail-closed）。
"""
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
PLATFORM_ROOT = HERE.parents[2]  # assets -> integration -> tests -> platform
MIG_DIR = PLATFORM_ROOT / "infra" / "migrations"
sys.path.insert(0, str(PLATFORM_ROOT))
sys.path.insert(0, str(PLATFORM_ROOT / "apps" / "api-host" / "src"))

from scripts.evidence_output import EvidencePublishError, publish_evidence_text  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from api_host.main import create_app  # noqa: E402
from api_host.security import AuthConfig, NoRevocation, StaticAuthz, SingleKeySecrets, SystemClock  # noqa: E402
from modules.identity.issuer import IssuerConfig, LocalTestIssuer  # noqa: E402

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"
HOST_PORT = int(os.environ.get("LOC_DB_PORT", "55433"))  # 避開 T04 http 測試的 55432

ISS = "https://local-test-issuer.location.test"
AUD = "location-api"
SECRET = b"t05-r1-local-test-issuer-hs256-secret-DO-NOT-USE-IN-PROD"
KID = "t05-test-key-1"
AUTHZ = 7

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
PA = "a0000000-0000-0000-0000-0000000000a1"
PR = "a0000000-0000-0000-0000-0000000000a2"
PN = "a0000000-0000-0000-0000-0000000000a3"
PB = "b0000000-0000-0000-0000-0000000000b1"
SITE_A1 = "50000000-0000-0000-0000-0000000000a1"
SITE_A2 = "50000000-0000-0000-0000-0000000000a2"
SITE_B1 = "50000000-0000-0000-0000-0000000000b1"
CTX_A_WIDE = "c0000000-0000-0000-0000-0000000a0001"   # PA, site NULL（租戶內全站）
CTX_A_PIN = "c0000000-0000-0000-0000-0000000a0002"    # PA, site SITE_A1（只允許 A1）
CTX_A_READ = "c0000000-0000-0000-0000-0000000a0003"   # PR, site SITE_A1（唯讀）
CTX_A_NONE = "c0000000-0000-0000-0000-0000000a0004"   # PN, site NULL（沒有角色）
CTX_B_WIDE = "c0000000-0000-0000-0000-0000000b0001"   # PB, site NULL
ROLE_A_MANAGER = "d0000000-0000-0000-0000-0000000000a1"
ROLE_A_READER = "d0000000-0000-0000-0000-0000000000a2"
ROLE_B_MANAGER = "d0000000-0000-0000-0000-0000000000b1"

results = []


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (" :: " + detail) if detail else ""), flush=True)


def finish():
    ok = all(item[1] for item in results)
    summary = "\n".join("[%s] %s%s" % ("PASS" if passed else "FAIL", name,
                                         (" :: " + detail) if detail else "")
                        for name, passed, detail in results)
    summary += "\n==== 總結 %d/%d PASS ====\n" % (
        sum(1 for item in results if item[1]), len(results))
    out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-ASSET-RBAC" / "commands" / "verify-assets-http-summary.txt"
    try:
        publish_evidence_text(
            out_f,
            summary + "\n產生時間(本機)：" + time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            evidence_root=PLATFORM_ROOT / "qf" / "evidence",
        )
    except EvidencePublishError as exc:
        print("WARN 無法寫 summary: %s" % exc, file=sys.stderr)
        ok = False
    print("\n" + summary, flush=True)
    return 0 if ok else 1


def sh(args, data=None, timeout=120):
    r = subprocess.run(args, input=data, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode, (r.stdout or ""), (r.stderr or "")


def psql_script(cn, body):
    return sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB,
               "-v", "ON_ERROR_STOP=1", "-f", "-"], data=body)


def wait_ready(cn, tries=60):
    for _ in range(tries):
        rc, out, _ = sh(["docker", "exec", cn, "psql",
                         "postgresql://%s:%s@127.0.0.1:5432/%s" % (PGUSER, PGPW, PGDB),
                         "-tAc", "SELECT 1"])
        if rc == 0 and out.strip() == "1":
            return True
        time.sleep(1)
    return False


def tok(issuer, sub, ctx, tenant):
    return issuer.mint_access_token(
        sub=sub, sid="s-" + ctx[-6:], jti="j-" + ctx[-6:], installation_id=INST,
        brand_id="brand-1", tenant_id=tenant, active_context_id=ctx,
        organization_id="org-1", membership_id="mem-" + sub[:6], authz_version=AUTHZ)


def main():
    dependency = (MIG_DIR / "9999_missing_authorization_catalog.sql"
                  if os.environ.get("LOC_ASSET_RBAC_DEPENDENCY_FIXTURE") == "1"
                  else MIG_DIR / "0017_authorization_catalog.sql")
    record("DEPENDENCY 權限目錄 migration 存在", dependency.is_file(), dependency.name)
    if not dependency.is_file():
        return finish()

    cn = "loc-t05-assets-http-%d" % int(time.time())
    rc, _, err = sh(["docker", "run", "-d", "--name", cn, "-p", "%d:5432" % HOST_PORT,
                     "-e", "POSTGRES_USER=%s" % PGUSER, "-e", "POSTGRES_PASSWORD=%s" % PGPW,
                     "-e", "POSTGRES_DB=%s" % PGDB, IMAGE])
    if rc != 0:
        print("INFRA-FAIL 無法啟動容器: " + err.strip(), file=sys.stderr)
        return 2
    try:
        if not wait_ready(cn):
            print("INFRA-FAIL 容器未就緒", file=sys.stderr)
            return 2

        _, imgid, _ = sh(["docker", "inspect", "-f", "{{.Image}}", cn])
        _, rd, _ = sh(["docker", "image", "inspect", "-f", "{{json .RepoDigests}}", imgid.strip()])
        record("digest 綁定（固定映像）", PINNED_DIGEST in rd, rd.strip()[:80])

        files = sorted(MIG_DIR.glob("0*.sql"))
        for f in files:
            rc, _, e = psql_script(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                print("INFRA-FAIL migration %s: %s" % (f.name, e[-200:]), file=sys.stderr)
                return 2
        record("所有 migration 乾淨套用", True, "%d 檔" % len(files))

        rc, _, e = psql_script(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES
 ('{TA}','{INST}','tenantA','A'),('{TB}','{INST}','tenantB','B');
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name) VALUES
 ('{PA}','{INST}','{TA}','sub-A','Alice Manager'),
 ('{PR}','{INST}','{TA}','sub-R','Rita Reader'),
 ('{PN}','{INST}','{TA}','sub-N','No Role'),
 ('{PB}','{INST}','{TB}','sub-B','Bob Manager');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A1}','{INST}','{TA}','siteA1','Site A1'),
 ('{SITE_A2}','{INST}','{TA}','siteA2','Site A2'),
 ('{SITE_B1}','{INST}','{TB}','siteB1','Site B1');
INSERT INTO active_contexts (id, installation_id, tenant_id, principal_id, site_id) VALUES
 ('{CTX_A_WIDE}','{INST}','{TA}','{PA}',NULL),
 ('{CTX_A_PIN}','{INST}','{TA}','{PA}','{SITE_A1}'),
 ('{CTX_A_READ}','{INST}','{TA}','{PR}','{SITE_A1}'),
 ('{CTX_A_NONE}','{INST}','{TA}','{PN}',NULL),
 ('{CTX_B_WIDE}','{INST}','{TB}','{PB}',NULL);
INSERT INTO tenant_roles(id,installation_id,tenant_id,code,name) VALUES
 ('{ROLE_A_MANAGER}','{INST}','{TA}','asset_manager','Asset Manager'),
 ('{ROLE_A_READER}','{INST}','{TA}','asset_reader','Asset Reader'),
 ('{ROLE_B_MANAGER}','{INST}','{TB}','asset_manager','Asset Manager');
INSERT INTO role_capability_grants(installation_id,tenant_id,role_id,capability_code) VALUES
 ('{INST}','{TA}','{ROLE_A_MANAGER}','assets.asset.read'),
 ('{INST}','{TA}','{ROLE_A_MANAGER}','assets.asset.manage'),
 ('{INST}','{TA}','{ROLE_A_READER}','assets.asset.read'),
 ('{INST}','{TB}','{ROLE_B_MANAGER}','assets.asset.read'),
 ('{INST}','{TB}','{ROLE_B_MANAGER}','assets.asset.manage');
INSERT INTO role_assignments(installation_id,tenant_id,principal_id,role_id,site_id) VALUES
 ('{INST}','{TA}','{PA}','{ROLE_A_MANAGER}',NULL),
 ('{INST}','{TA}','{PR}','{ROLE_A_READER}','{SITE_A1}'),
 ('{INST}','{TB}','{PB}','{ROLE_B_MANAGER}',NULL);
""")
        record("seed 兩租戶、角色、能力與五種登入情境", rc == 0,
               (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        dsn = "postgresql+psycopg2://%s:%s@127.0.0.1:%d/%s" % (PGUSER, PGPW, HOST_PORT, PGDB)
        app = create_app(
            dsn=dsn, auth=AuthConfig(iss=ISS, aud=AUD, secret=SECRET, kid=KID),
            clock=SystemClock(), secrets=SingleKeySecrets(SECRET, KID),
            revocation=NoRevocation(), authz=StaticAuthz(AUTHZ),
        )
        ready = False
        for _ in range(30):
            try:
                with app.state.engine.connect() as c:
                    c.execute(text("SELECT 1"))
                ready = True
                break
            except Exception:
                time.sleep(1)
        record("host 連線就緒（psycopg2→映射埠）", ready)
        if not ready:
            return 2

        issuer = LocalTestIssuer(IssuerConfig(iss=ISS, aud=AUD, secret=SECRET, kid=KID),
                                 now_epoch=SystemClock().now_epoch)
        client = TestClient(app, raise_server_exceptions=False)

        t_a = tok(issuer, PA, CTX_A_WIDE, TA)
        t_apin = tok(issuer, PA, CTX_A_PIN, TA)
        t_read = tok(issuer, PR, CTX_A_READ, TA)
        t_none = tok(issuer, PN, CTX_A_NONE, TA)
        t_b = tok(issuer, PB, CTX_B_WIDE, TB)
        AH = {"Authorization": "Bearer " + t_a}
        APINH = {"Authorization": "Bearer " + t_apin}
        RH = {"Authorization": "Bearer " + t_read}
        NH = {"Authorization": "Bearer " + t_none}
        BH = {"Authorization": "Bearer " + t_b}

        if os.environ.get("LOC_ASSET_RBAC_MUTATION_FIXTURE") == "1":
            import api_host.routes_resources as routes_resources
            routes_resources.require_capability = lambda *args, **kwargs: None
            r = client.get("/v1/assets?site_id=%s" % SITE_A1, headers=NH)
            record("MUTATION 拿掉權限檢查後，無角色者仍應被拒絕",
                   r.status_code == 403,
                   "status=%s（故意預期此 fixture 失敗）" % r.status_code)
            return finish()

        # ── /v1/sites（list）─────────────────────────────────────
        r = client.get("/v1/sites", headers=AH)
        body = r.json() if r.status_code == 200 else {}
        ids = sorted(s.get("id") for s in body.get("items", [])) if r.status_code == 200 else []
        site_shape_ok = all(
            set(s.keys()) >= {"id", "code", "name", "site_type", "timezone", "status"}
            for s in body.get("items", [])
        )
        record("ALLOW A(wide) GET /v1/sites → 200 且見 A1+A2、結構符 Base_Site",
               r.status_code == 200 and ids == sorted([SITE_A1, SITE_A2]) and site_shape_ok,
               "status=%s ids=%s" % (r.status_code, ids))

        r = client.get("/v1/sites", headers=APINH)
        ids = sorted(s.get("id") for s in r.json().get("items", [])) if r.status_code == 200 else []
        record("ALLOW A(pinned A1) GET /v1/sites → 只見 A1（site scope 收斂）",
               r.status_code == 200 and ids == [SITE_A1], "status=%s ids=%s" % (r.status_code, ids))

        r = client.get("/v1/sites", headers=BH)
        ids = sorted(s.get("id") for s in r.json().get("items", [])) if r.status_code == 200 else []
        record("ISOLATION B GET /v1/sites → 只見 B1、看不到 A（RLS）",
               r.status_code == 200 and ids == [SITE_B1], "status=%s ids=%s" % (r.status_code, ids))

        r = client.get("/v1/sites")
        record("DENY 無 token GET /v1/sites → 401",
               r.status_code == 401 and (r.json() or {}).get("code") == "AUTH_TOKEN_MISSING",
               "status=%s" % r.status_code)

        # ── /v1/assets（create）──────────────────────────────────
        r = client.post("/v1/assets", headers=AH, json={
            "site_id": SITE_A1, "asset_code": "AST-001", "name": "Asset One", "asset_type": "equipment"})
        a = r.json() if r.status_code == 201 else {}
        asset_id = a.get("id", "")
        shape_ok = (set(a.keys()) >= {"id", "site_id", "asset_code", "name", "asset_type",
                                      "criticality", "status", "row_version"})
        record("ALLOW A create asset → 201、結構符 Base_Asset、預設 criticality=normal/status=active/row_version=1",
               r.status_code == 201 and shape_ok and a.get("site_id") == SITE_A1
               and a.get("asset_code") == "AST-001" and a.get("criticality") == "normal"
               and a.get("status") == "active" and a.get("row_version") == 1,
               "status=%s body=%s" % (r.status_code, {k: a.get(k) for k in ("criticality", "status", "row_version")}))
        record("create asset → 回 Location header",
               r.headers.get("location", "").endswith("/v1/assets/" + asset_id) if asset_id else False,
               "loc=%s" % r.headers.get("location"))

        # ── 角色能力：無角色預設拒絕、唯讀角色不可寫入 ─────────────
        r = client.get("/v1/assets?site_id=%s" % SITE_A1, headers=NH)
        record("BLOCKED-VIOLATION 無角色者讀資產 → 403 PERMISSION_DENIED",
               r.status_code == 403 and (r.json() or {}).get("code") == "PERMISSION_DENIED",
               "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))

        r = client.get("/v1/assets?site_id=%s" % SITE_A1, headers=RH)
        record("ALLOW 唯讀角色讀資產 → 200",
               r.status_code == 200 and asset_id in [x.get("id") for x in r.json().get("items", [])],
               "status=%s" % r.status_code)

        r = client.get("/v1/assets/%s" % asset_id, headers=RH)
        record("ALLOW 唯讀角色看資產明細 → 200",
               r.status_code == 200 and (r.json() or {}).get("id") == asset_id,
               "status=%s" % r.status_code)

        r = client.post("/v1/assets", headers=RH, json={
            "site_id": SITE_A1, "asset_code": "AST-READ-DENY", "name": "Denied", "asset_type": "tool"})
        record("DENY 唯讀角色新增資產 → 403 PERMISSION_DENIED",
               r.status_code == 403 and (r.json() or {}).get("code") == "PERMISSION_DENIED",
               "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))

        r = client.patch("/v1/assets/%s" % asset_id,
                         headers={**RH, "If-Match": '"1"'}, json={"name": "Denied"})
        record("DENY 唯讀角色修改資產 → 403 PERMISSION_DENIED",
               r.status_code == 403 and (r.json() or {}).get("code") == "PERMISSION_DENIED",
               "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))

        rc, _, e = psql_script(cn, f"""
UPDATE role_assignments SET status='revoked', valid_until=now()
 WHERE tenant_id='{TA}' AND principal_id='{PR}' AND role_id='{ROLE_A_READER}' AND status='active';
""")
        r = client.get("/v1/assets?site_id=%s" % SITE_A1, headers=RH)
        record("DENY 唯讀角色撤銷後立即失去資產讀取權",
               rc == 0 and r.status_code == 403 and (r.json() or {}).get("code") == "PERMISSION_DENIED",
               "db=%s status=%s code=%s" % (rc, r.status_code, (r.json() or {}).get("code")))

        # ── /v1/assets（list）────────────────────────────────────
        r = client.get("/v1/assets?site_id=%s" % SITE_A1, headers=AH)
        page = r.json() if r.status_code == 200 else {}
        got = [x.get("id") for x in page.get("items", [])]
        record("ALLOW A list ?site_id=A1 → 200 AssetPage 含剛建 asset",
               r.status_code == 200 and asset_id in got and "items" in page,
               "status=%s n=%d" % (r.status_code, len(got)))

        r = client.get("/v1/assets?site_id=%s&status=active" % SITE_A1, headers=AH)
        record("ALLOW A list 帶 status=active 過濾 → 200 含該 asset",
               r.status_code == 200 and asset_id in [x.get("id") for x in r.json().get("items", [])],
               "status=%s" % r.status_code)

        # 分頁 roundtrip + cursor 嚴格驗證（R2 Minor 回歸）：建第二個 asset，limit=1 取 next_cursor→下一頁。
        client.post("/v1/assets", headers=AH, json={
            "site_id": SITE_A1, "asset_code": "AST-002", "name": "Asset Two", "asset_type": "tool"})
        r = client.get("/v1/assets?site_id=%s&limit=1" % SITE_A1, headers=AH)
        pg1 = r.json() if r.status_code == 200 else {}
        nc = pg1.get("next_cursor")
        page1_ids = [x.get("id") for x in pg1.get("items", [])]
        record("ALLOW A list limit=1 → 200、1 列、回 next_cursor",
               r.status_code == 200 and len(page1_ids) == 1 and bool(nc),
               "status=%s n=%d has_cursor=%s" % (r.status_code, len(page1_ids), bool(nc)))
        r = client.get("/v1/assets?site_id=%s&limit=1&cursor=%s" % (SITE_A1, nc or ""), headers=AH)
        page2_ids = [x.get("id") for x in r.json().get("items", [])] if r.status_code == 200 else []
        record("ALLOW A list 帶 next_cursor → 200、取得不同下一頁",
               r.status_code == 200 and len(page2_ids) == 1 and page2_ids[0] not in page1_ids,
               "status=%s page2=%s" % (r.status_code, page2_ids))
        # 用 params= 讓 httpx 正確百分比編碼特殊字元（含換行），確保請求送達伺服器端驗證。
        for label, bad in (("非 base64", "!!!bad"), ("尾端換行", (nc or "x") + "\n"), ("過長", "A" * 513)):
            r = client.get("/v1/assets", params={"site_id": SITE_A1, "cursor": bad}, headers=AH)
            record("DENY A list 非法 cursor（%s）→ 400 VALIDATION_FAILED" % label,
                   r.status_code == 400 and (r.json() or {}).get("code") == "VALIDATION_FAILED",
                   "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))

        # ── /v1/assets/{id}（get）────────────────────────────────
        r = client.get("/v1/assets/%s" % asset_id, headers=AH)
        d = r.json() if r.status_code == 200 else {}
        record("ALLOW A get asset → 200 AssetDetail（bindings=[]、含 Base_Asset 欄位）",
               r.status_code == 200 and d.get("id") == asset_id and d.get("bindings") == []
               and d.get("asset_code") == "AST-001",
               "status=%s bindings=%s" % (r.status_code, d.get("bindings")))

        # ── /v1/assets/{id}（patch 樂觀鎖）───────────────────────
        r = client.patch("/v1/assets/%s" % asset_id, headers={**AH, "If-Match": '"1"'},
                          json={"name": "Renamed", "criticality": "high", "status": "maintenance"})
        d = r.json() if r.status_code == 200 else {}
        record("ALLOW A patch If-Match \"1\" → 200、row_version→2、欄位更新",
               r.status_code == 200 and d.get("row_version") == 2 and d.get("name") == "Renamed"
               and d.get("criticality") == "high" and d.get("status") == "maintenance",
               "status=%s rv=%s" % (r.status_code, d.get("row_version")))

        r = client.patch("/v1/assets/%s" % asset_id, headers={**AH, "If-Match": '"1"'},
                          json={"name": "StaleTry"})
        record("DENY A patch 過期 If-Match \"1\" → 428 AGGREGATE_VERSION_CONFLICT",
               r.status_code == 428 and (r.json() or {}).get("code") == "AGGREGATE_VERSION_CONFLICT",
               "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))

        r = client.patch("/v1/assets/%s" % asset_id, headers=AH, json={"name": "NoIfMatch"})
        record("DENY A patch 缺 If-Match → 428 AGGREGATE_VERSION_CONFLICT",
               r.status_code == 428 and (r.json() or {}).get("code") == "AGGREGATE_VERSION_CONFLICT",
               "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))

        # ── 跨租戶引用拒絕（不採信 body 的 site_id）────────────────
        r = client.post("/v1/assets", headers=AH, json={
            "site_id": SITE_B1, "asset_code": "AST-EVIL", "name": "Evil", "asset_type": "equipment"})
        record("DENY A create asset 指向 B 的 site（body 跨租戶）→ 403 SITE_SCOPE_DENIED（複合 FK/情境擋）",
               r.status_code == 403 and (r.json() or {}).get("code") == "SITE_SCOPE_DENIED",
               "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))

        # ── 兩租戶隔離（list / get）──────────────────────────────
        r = client.get("/v1/assets?site_id=%s" % SITE_A1, headers=BH)
        record("ISOLATION B list ?site_id=A1 → 200 但 0 列（RLS 看不到 A 的 asset）",
               r.status_code == 200 and r.json().get("items") == [], "status=%s" % r.status_code)

        r = client.get("/v1/assets/%s" % asset_id, headers=BH)
        record("ISOLATION B get A 的 asset → 404 NOT_FOUND（隱藏存在）",
               r.status_code == 404 and (r.json() or {}).get("code") == "NOT_FOUND",
               "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))

        # ── site scope（同租戶跨站點）────────────────────────────
        r = client.get("/v1/assets?site_id=%s" % SITE_A2, headers=APINH)
        record("DENY A(pinned A1) list ?site_id=A2 → 403 SITE_SCOPE_DENIED（site 由情境決定）",
               r.status_code == 403 and (r.json() or {}).get("code") == "SITE_SCOPE_DENIED",
               "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))

        r = client.get("/v1/assets?site_id=%s" % SITE_A1, headers=APINH)
        record("ALLOW A(pinned A1) list ?site_id=A1 → 200",
               r.status_code == 200 and "items" in (r.json() or {}), "status=%s" % r.status_code)

        r = client.post("/v1/assets", headers=APINH, json={
            "site_id": SITE_A2, "asset_code": "AST-OOS", "name": "OutOfScope", "asset_type": "tool"})
        record("DENY A(pinned A1) create asset 於 A2 → 403 SITE_SCOPE_DENIED",
               r.status_code == 403 and (r.json() or {}).get("code") == "SITE_SCOPE_DENIED",
               "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))

        return finish()
    finally:
        sh(["docker", "rm", "-f", cn])


if __name__ == "__main__":
    sys.exit(main())
