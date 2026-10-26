#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T09B slice 2/3 dev bootstrap：一鍵起一個可點的安全事件操作台（僅本機/測試）。

做什麼：
1. 起固定 digest 的 postgis 容器、套全部 migration、seed 一租戶/站/裝置＋principal＋active_context。
2. 以 LocalTestIssuer 發一個測試 token（本機測試憑證，非正式）。
3. 啟動 uvicorn（127.0.0.1，預設 8099），印出 token＋device_id＋操作台 URL。
   瀏覽器開 URL，把 token 貼進頁面，即可建立 SOS→列表→詳情。

🔴 僅供本機/測試：使用本機測試憑證、綁 127.0.0.1；不連正式資料、不對外。Ctrl+C 結束並移除容器。

用法：python scripts/dev_safety_console.py   （需 Docker）
"""
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLATFORM_ROOT = HERE.parent
sys.path.insert(0, str(PLATFORM_ROOT))
sys.path.insert(0, str(PLATFORM_ROOT / "apps" / "api-host" / "src"))

MIG_DIR = PLATFORM_ROOT / "infra" / "migrations"
PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"
HOST_PORT = int(os.environ.get("LOC_DB_PORT", "55440"))
APP_PORT = int(os.environ.get("LOC_APP_PORT", "8099"))

ISS = "https://local-test-issuer.location.test"
AUD = "location-api"
SECRET = b"t09b-devconsole-local-test-secret-DO-NOT-USE-IN-PROD"
KID = "t09b-devconsole-key-1"
AUTHZ = 7

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
PA = "a0000000-0000-0000-0000-0000000000a1"
SITE_A1 = "50000000-0000-0000-0000-0000000000a1"
DEV_A = "d9000000-0000-0000-0000-0000000000a1"
CTX_A = "c0000000-0000-0000-0000-0000000a0001"


def sh(args, data=None, timeout=180):
    r = subprocess.run(args, input=data, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode, (r.stdout or ""), (r.stderr or "")


def main():
    cn = "loc-t09b-devconsole-%d" % int(time.time())
    print("[*] 啟動 postgis 容器 %s（port %d）..." % (cn, HOST_PORT), flush=True)
    # DB 容器只綁 127.0.0.1（Codex 模組複審 Minor：勿綁 0.0.0.0 對外；本機測試密碼為拋棄式）。
    rc, _, err = sh(["docker", "run", "-d", "--name", cn, "-p", "127.0.0.1:%d:5432" % HOST_PORT,
                     "-e", "POSTGRES_USER=%s" % PGUSER, "-e", "POSTGRES_PASSWORD=%s" % PGPW,
                     "-e", "POSTGRES_DB=%s" % PGDB, IMAGE])
    if rc != 0:
        print("容器啟動失敗: " + err.strip(), file=sys.stderr)
        return 2
    try:
        for _ in range(60):
            rc, out, _ = sh(["docker", "exec", cn, "psql", "postgresql://%s:%s@127.0.0.1:5432/%s" % (PGUSER, PGPW, PGDB), "-tAc", "SELECT 1"])
            if rc == 0 and out.strip() == "1":
                break
            time.sleep(1)
        print("[*] 套用 migration ...", flush=True)
        for f in sorted(MIG_DIR.glob("0*.sql")):
            rc, _, e = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-v", "ON_ERROR_STOP=1", "-f", "-"], data=f.read_text(encoding="utf-8"))
            if rc != 0:
                print("migration %s 失敗: %s" % (f.name, e[-200:]), file=sys.stderr)
                return 2
        print("[*] seed 一租戶/站/裝置 ...", flush=True)
        seed = f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES ('{TA}','{INST}','tA','A');
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name) VALUES ('{PA}','{INST}','{TA}','sub-A','Alice');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES ('{SITE_A1}','{INST}','{TA}','sA1','SA1');
INSERT INTO active_contexts (id, installation_id, tenant_id, principal_id, site_id) VALUES ('{CTX_A}','{INST}','{TA}','{PA}',NULL);
INSERT INTO devices (id, installation_id, tenant_id, site_id, device_code) VALUES ('{DEV_A}','{INST}','{TA}','{SITE_A1}','SN-A');
"""
        rc, _, e = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-v", "ON_ERROR_STOP=1", "-f", "-"], data=seed)
        if rc != 0:
            print("seed 失敗: " + e, file=sys.stderr)
            return 2

        # 僅 dev bootstrap 開啟 /console/safety（正式 create_app 預設不掛此操作台）。
        os.environ["LOC_ENABLE_DEV_CONSOLE"] = "1"
        from api_host.main import create_app
        from api_host.security import AuthConfig, NoRevocation, SingleKeySecrets, StaticAuthz, SystemClock
        from modules.identity.issuer import IssuerConfig, LocalTestIssuer

        dsn = "postgresql+psycopg2://%s:%s@127.0.0.1:%d/%s" % (PGUSER, PGPW, HOST_PORT, PGDB)
        app = create_app(dsn=dsn, auth=AuthConfig(iss=ISS, aud=AUD, secret=SECRET, kid=KID),
                         clock=SystemClock(), secrets=SingleKeySecrets(SECRET, KID),
                         revocation=NoRevocation(), authz=StaticAuthz(AUTHZ))
        issuer = LocalTestIssuer(IssuerConfig(iss=ISS, aud=AUD, secret=SECRET, kid=KID), now_epoch=SystemClock().now_epoch)
        token = issuer.mint_access_token(sub=PA, sid="s-dev", jti="j-" + uuid.uuid4().hex[:8], installation_id=INST,
                                         brand_id="brand-1", tenant_id=TA, active_context_id=CTX_A,
                                         organization_id="org-1", membership_id="mem-A", authz_version=AUTHZ)
        url = "http://127.0.0.1:%d/console/safety" % APP_PORT
        print("\n" + "=" * 72)
        print("  Safety Console 已就緒（dev-only）")
        print("  開瀏覽器： %s" % url)
        print("  可用 device_id： %s" % DEV_A)
        print("  貼到頁面的 Bearer Token：\n")
        print(token)
        print("\n  （Ctrl+C 結束並移除容器）")
        print("=" * 72 + "\n", flush=True)

        import uvicorn
        uvicorn.run(app, host="127.0.0.1", port=APP_PORT, log_level="warning")
        return 0
    finally:
        print("\n[*] 移除容器 %s ..." % cn, flush=True)
        sh(["docker", "rm", "-f", cn])


if __name__ == "__main__":
    sys.exit(main())
