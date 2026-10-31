#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T11-DEV-LOGIN dev 登入端點 HTTP 整合四面活證（旗標閘＋登入→/v1/me 鏈＋DENY＋竄改）。

taskId: location-platform-t11-dev-login-20261101｜risk: L（認證相關；旗標預設 off、僅測試 issuer）

端點 /v1/auth/dev-login* 用現有 LocalTestIssuer 簽發示範帳號 token。走真 DB 鏈：
seed principal/active_context → dev-login 簽 token → 同鏈 require_principal→RLS→/v1/me。

四面：
 - GATE（旗標）：未設 LOC_ENABLE_DEV_LOGIN → 路由不註冊 → GET/POST 回 404（正式預設不曝露）。
 - ALLOW：旗標 on → GET users 列出 alice；POST {alice} 回 token；該 token 過 /v1/me（display_name=Alice）。
 - DENY：POST 未知帳號 → 400；旗標 on 但竄改 token → /v1/me 401（證驗章承重、dev-login 非繞過）。
 - MUTATION 對照：用「錯密鑰」自簽 token → /v1/me 401（證 dev-login 用的是 app 設定密鑰、非任意可偽造）。
退出碼：全 PASS=0；任一 FAIL／基礎設施=非零（fail-closed）。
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
PLATFORM_ROOT = HERE.parents[2]
MIG_DIR = PLATFORM_ROOT / "infra" / "migrations"
sys.path.insert(0, str(PLATFORM_ROOT))
sys.path.insert(0, str(PLATFORM_ROOT / "apps" / "api-host" / "src"))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from api_host.main import create_app  # noqa: E402
from api_host.security import (  # noqa: E402
    AuthConfig, NoRevocation, SingleKeySecrets, StaticAuthz, SystemClock,
)
from modules.identity.issuer import IssuerConfig, LocalTestIssuer  # noqa: E402

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"
HOST_PORT = 55441

ISS = "https://local-test-issuer.location.test"
AUD = "location-api"
SECRET = b"devlogin-local-test-issuer-hs256-secret-DO-NOT-USE-IN-PROD"
KID = "devlogin-test-key-1"
AUTHZ = 7

# 必須與 routes_auth_dev.DEV_ROSTER["alice"] 一致，否則簽出的 token 過不了 /v1/me。
INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
PA = "a0000000-0000-0000-0000-0000000000a1"
CTX_A = "c0000000-0000-0000-0000-0000000a0001"

ENV_FLAG = "LOC_ENABLE_DEV_LOGIN"
results = []


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (" :: " + detail) if detail else ""), flush=True)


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


def _mk_app(dsn):
    return create_app(
        dsn=dsn, auth=AuthConfig(iss=ISS, aud=AUD, secret=SECRET, kid=KID),
        clock=SystemClock(), secrets=SingleKeySecrets(SECRET, KID),
        revocation=NoRevocation(), authz=StaticAuthz(AUTHZ),
    )


def main():
    cn = "loc-devlogin-http-%d" % int(time.time())
    rc, _, err = sh(["docker", "run", "-d", "--name", cn,
                     "-p", "127.0.0.1:%d:5432" % HOST_PORT,
                     "-e", "POSTGRES_USER=%s" % PGUSER, "-e", "POSTGRES_PASSWORD=%s" % PGPW,
                     "-e", "POSTGRES_DB=%s" % PGDB, IMAGE])
    if rc != 0:
        print("INFRA-FAIL 無法啟動容器: " + err.strip(), file=sys.stderr)
        return 2
    saved_flag = os.environ.get(ENV_FLAG)
    try:
        if not wait_ready(cn):
            print("INFRA-FAIL 容器未就緒", file=sys.stderr)
            return 2
        for f in sorted(MIG_DIR.glob("0*.sql")):
            rc, _, e = psql_script(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                print("INFRA-FAIL migration %s: %s" % (f.name, e[-200:]), file=sys.stderr)
                return 2
        # seed：對應 DEV_ROSTER["alice"]（active_context site_id NULL）。
        psql_script(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES ('{TA}','{INST}','tenantA','A');
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name) VALUES
 ('{PA}','{INST}','{TA}','sub-A','Alice');
INSERT INTO active_contexts (id, installation_id, tenant_id, principal_id, site_id) VALUES
 ('{CTX_A}','{INST}','{TA}','{PA}',NULL);
""")

        dsn = "postgresql+psycopg2://%s:%s@127.0.0.1:%d/%s" % (PGUSER, PGPW, HOST_PORT, PGDB)

        # ---- GATE：旗標 off → 路由不註冊 → 404 ----------------------------------------
        os.environ.pop(ENV_FLAG, None)
        app_off = _mk_app(dsn)
        ready = False
        for _ in range(30):
            try:
                with app_off.state.engine.connect() as c:
                    c.execute(text("SELECT 1"))
                ready = True
                break
            except Exception:  # noqa: BLE001
                time.sleep(1)
        record("host 連線就緒（psycopg2→映射埠）", ready)
        if not ready:
            return 2

        client_off = TestClient(app_off, raise_server_exceptions=False)
        r = client_off.get("/v1/auth/dev-login/users")
        record("GATE 旗標 off → GET /v1/auth/dev-login/users 404", r.status_code == 404,
               "status=%s" % r.status_code)
        r = client_off.post("/v1/auth/dev-login", json={"username": "alice"})
        record("GATE 旗標 off → POST /v1/auth/dev-login 404", r.status_code == 404,
               "status=%s" % r.status_code)

        # ---- 旗標 on：註冊路由 -------------------------------------------------------
        os.environ[ENV_FLAG] = "1"
        app = _mk_app(dsn)
        client = TestClient(app, raise_server_exceptions=False)

        # ALLOW：列出示範帳號
        r = client.get("/v1/auth/dev-login/users")
        users = (r.json() or {}).get("users", []) if r.status_code == 200 else []
        record("ALLOW GET users → 200 且含 alice", r.status_code == 200
               and any(u.get("username") == "alice" for u in users),
               "users=%s" % [u.get("username") for u in users])

        # ALLOW：登入取得 token
        r = client.post("/v1/auth/dev-login", json={"username": "alice"})
        tok = (r.json() or {}).get("token", "") if r.status_code == 200 else ""
        record("ALLOW POST dev-login{alice} → 200＋token", r.status_code == 200 and bool(tok),
               "status=%s token_len=%s" % (r.status_code, len(tok)))

        # ALLOW：該 token 過 /v1/me（真鏈：auth→RLS→CurrentUser）
        r = client.get("/v1/me", headers={"Authorization": "Bearer " + tok})
        me = r.json() if r.status_code == 200 else {}
        record("ALLOW dev-login token → /v1/me 200 且 display_name=Alice",
               r.status_code == 200 and me.get("display_name") == "Alice",
               "status=%s name=%s" % (r.status_code, me.get("display_name")))

        # DENY：未知示範帳號 → 400
        r = client.post("/v1/auth/dev-login", json={"username": "nobody"})
        record("DENY POST dev-login{nobody} → 400", r.status_code == 400, "status=%s" % r.status_code)

        # DENY/MUTATION：竄改 token → /v1/me 401（證驗章承重）
        tampered = tok[:-3] + ("aaa" if tok[-3:] != "aaa" else "bbb")
        r = client.get("/v1/me", headers={"Authorization": "Bearer " + tampered})
        record("MUTATION 竄改 token → /v1/me 401（驗章承重）",
               r.status_code == 401, "status=%s" % r.status_code)

        # MUTATION 對照：用「錯密鑰」自簽同 claims → /v1/me 401（證 dev-login 用的是 app 真密鑰、非可偽造）
        forger = LocalTestIssuer(IssuerConfig(iss=ISS, aud=AUD, secret=b"WRONG-SECRET-attacker", kid=KID),
                                 now_epoch=SystemClock().now_epoch)
        bad = forger.mint_access_token(sub=PA, sid="s-x", jti="j-x", installation_id=INST,
                                       brand_id="brand-1", tenant_id=TA, active_context_id=CTX_A,
                                       organization_id="org-1", membership_id="mem-A", authz_version=AUTHZ)
        r = client.get("/v1/me", headers={"Authorization": "Bearer " + bad})
        record("MUTATION 錯密鑰自簽 token → /v1/me 401（簽章關卡承重）",
               r.status_code == 401, "status=%s" % r.status_code)

        ok = all(x[1] for x in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for x in results if x[1]), len(results))
        print("\n" + summary, flush=True)
        return 0 if ok else 1
    finally:
        if saved_flag is None:
            os.environ.pop(ENV_FLAG, None)
        else:
            os.environ[ENV_FLAG] = saved_flag
        sh(["docker", "rm", "-f", cn])


if __name__ == "__main__":
    sys.exit(main())
