#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-CIVILDEF-EVAC-DEMO 民防疏散 demo HTTP 整合四面活證（旗標閘＋身分閘＋payload 不變量）。

taskId: location-platform-civildef-evac-demo-20261031｜risk: L（新端點＋對外契約面；demo 旗標預設 off）
frozen intent sha256: 4b20934771f5e43473672b5de1930feb433e2f2cfede995dad2f45d4f141620f

端點本身不碰 DB／不碰真人個資（合成人口＋開放資料避難所唯讀）；但 require_principal 走真 DB 解析身分，
故沿用固定 digest postgis 容器＋seed principal/context，走真實鏈 HTTP Bearer→auth→SET LOCAL→RLS→CurrentUser。

四面：
 - GATE（旗標）：未設 LOC_ENABLE_CIVILDEF_DEMO → 路由不註冊 → POST 回 404（正式預設不曝露）；設=1 才註冊。
 - ALLOW：旗標 on＋合法 token → 200，且 payload 承重（容量硬約束 respected、naive 對比 overcrowding_avoided>0、
   naive 不 respected、配備和==budget、確定性兩呼叫位元相同）。
 - DENY（身分，fail-closed）：無 token→401、壞 token→401（不洩漏、非 500）。
 - VALIDATION：supply_budget 超界→400、impact 缺欄位→400、body 非 JSON→400。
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

from scripts.evidence_output import EvidencePublishError, publish_evidence_text  # noqa: E402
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
HOST_PORT = 55439

ISS = "https://local-test-issuer.location.test"
AUD = "location-api"
SECRET = b"civildef-demo-local-test-issuer-hs256-secret-DO-NOT-USE-IN-PROD"
KID = "civildef-test-key-1"
AUTHZ = 7

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
PA = "a0000000-0000-0000-0000-0000000000a1"
SITE_A = "50000000-0000-0000-0000-0000000000a1"
CTX_A = "c0000000-0000-0000-0000-00000000000a"

ENV_FLAG = "LOC_ENABLE_CIVILDEF_DEMO"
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
    cn = "loc-civildef-http-%d" % int(time.time())
    rc, _, err = sh(["docker", "run", "-d", "--name", cn,
                     "-p", "%d:5432" % HOST_PORT,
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
        psql_script(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES ('{TA}','{INST}','tenantA','A');
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name) VALUES
 ('{PA}','{INST}','{TA}','sub-A','Alice');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A}','{INST}','{TA}','siteA','Site A');
INSERT INTO active_contexts (id, installation_id, tenant_id, principal_id, site_id) VALUES
 ('{CTX_A}','{INST}','{TA}','{PA}','{SITE_A}');
""")

        dsn = "postgresql+psycopg2://%s:%s@127.0.0.1:%d/%s" % (PGUSER, PGPW, HOST_PORT, PGDB)

        # ---- GATE：旗標 off → 路由不註冊 → 404（正式預設不曝露）---------------------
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

        issuer = LocalTestIssuer(IssuerConfig(iss=ISS, aud=AUD, secret=SECRET, kid=KID),
                                 now_epoch=SystemClock().now_epoch)
        tok_a = issuer.mint_access_token(sub=PA, sid="sidA", jti="jtiA", installation_id=INST,
                                         brand_id="brand-1", tenant_id=TA, active_context_id=CTX_A,
                                         organization_id="org-1", membership_id="memA", authz_version=AUTHZ)

        client_off = TestClient(app_off, raise_server_exceptions=False)
        r = client_off.post("/v1/civildef/evac-plan", headers={"Authorization": "Bearer " + tok_a}, json={})
        record("GATE 旗標 off → POST /v1/civildef/evac-plan 404（路由未註冊）",
               r.status_code == 404, "status=%s" % r.status_code)

        # ---- 旗標 on：註冊路由 -------------------------------------------------------
        os.environ[ENV_FLAG] = "1"
        app = _mk_app(dsn)
        client = TestClient(app, raise_server_exceptions=False)

        # DENY 無 token → 401（身分閘 fail-closed）
        r = client.post("/v1/civildef/evac-plan", json={})
        record("DENY 無 token → 401",
               r.status_code == 401 and (r.json() or {}).get("code") == "AUTH_TOKEN_MISSING",
               "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))

        # DENY 壞 token → 401（非 500、不洩漏）
        r = client.post("/v1/civildef/evac-plan", headers={"Authorization": "Bearer not-a-jwt"}, json={})
        record("DENY 壞 token → 401（非 500）",
               r.status_code == 401 and (r.json() or {}).get("code") == "AUTH_TOKEN_INVALID",
               "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))

        # ALLOW：合法 token → 200＋payload 承重
        hdr = {"Authorization": "Bearer " + tok_a}
        r = client.post("/v1/civildef/evac-plan", headers=hdr,
                        json={"shelter_limit": 150, "cells": 60, "supply_budget": 10})
        ok200 = r.status_code == 200
        body = r.json() if ok200 else {}
        ev = body.get("evacuation", {})
        cmp = body.get("comparison_ai_vs_naive", {})
        supply = body.get("rescue_supply_prepositioning", [])
        record("ALLOW 旗標 on＋合法 token → 200", ok200, "status=%s" % r.status_code)
        record("ALLOW payload mode=civil-defense-demo", body.get("mode") == "civil-defense-demo")
        record("ALLOW AI 容量硬約束 respected（overcrowding==0）",
               ev.get("capacity_respected") is True and ev.get("overcrowding_total") == 0,
               "respected=%s overcrowding=%s" % (ev.get("capacity_respected"), ev.get("overcrowding_total")))
        record("ALLOW naive 對比 overcrowding_avoided>0 且 naive 不 respected",
               cmp.get("overcrowding_avoided", 0) > 0 and cmp.get("naive_capacity_respected") is False,
               "avoided=%s naive_respected=%s" % (cmp.get("overcrowding_avoided"),
                                                  cmp.get("naive_capacity_respected")))
        record("ALLOW util 均衡改善（AI<=naive）", cmp.get("util_balance_improved") is True,
               "ai_sd=%s nv_sd=%s" % (cmp.get("ai_util_stddev"), cmp.get("naive_util_stddev")))
        record("ALLOW 救難配備和==budget(10)", sum(x.get("units", 0) for x in supply) == 10,
               "sum=%s" % sum(x.get("units", 0) for x in supply))

        # 確定性：兩次相同請求 → 位元相同
        r2 = client.post("/v1/civildef/evac-plan", headers=hdr,
                         json={"shelter_limit": 150, "cells": 60, "supply_budget": 10})
        import json as _json
        record("確定性：相同請求兩呼叫 payload 位元相同",
               r2.status_code == 200 and _json.dumps(body, sort_keys=True) == _json.dumps(r2.json(), sort_keys=True))

        # VALIDATION：supply_budget 超界 → 400
        r = client.post("/v1/civildef/evac-plan", headers=hdr, json={"supply_budget": 0})
        record("VALIDATION supply_budget=0 → 400",
               r.status_code == 400 and (r.json() or {}).get("code") == "VALIDATION_FAILED",
               "status=%s" % r.status_code)
        r = client.post("/v1/civildef/evac-plan", headers=hdr, json={"supply_budget": 99999})
        record("VALIDATION supply_budget 超上限 → 400", r.status_code == 400, "status=%s" % r.status_code)

        # VALIDATION：impact 缺欄位 → 400
        r = client.post("/v1/civildef/evac-plan", headers=hdr, json={"impact": {"lat": 25.0}})
        record("VALIDATION impact 缺 lng/radius_km → 400", r.status_code == 400, "status=%s" % r.status_code)

        # VALIDATION：body 非 JSON → 400
        r = client.post("/v1/civildef/evac-plan",
                        headers={**hdr, "Content-Type": "application/json"}, content=b"not-json")
        record("VALIDATION body 非合法 JSON → 400", r.status_code == 400, "status=%s" % r.status_code)

        # VALIDATION：impact 壞型別（lat 非數值）→ 400（Codex Major1 回歸：不得 500）
        r = client.post("/v1/civildef/evac-plan", headers=hdr,
                        json={"impact": {"lat": "x", "lng": 121.0, "radius_km": 3.0}})
        record("VALIDATION impact lat 非數值 → 400（非 500）",
               r.status_code == 400 and (r.json() or {}).get("code") == "VALIDATION_FAILED",
               "status=%s" % r.status_code)

        # DEPENDENCY 503 活證（Codex Major2）：避難所開放資料缺檔 → fail-closed 503（非 500）。
        # load_shelters 於呼叫時讀模組全域 DEFAULT_SHELTER_GEOJSON；暫改指向不存在路徑以觸發讀檔失敗。
        import scripts.civildef_demo_fixture as _fix
        _saved_path = _fix.DEFAULT_SHELTER_GEOJSON
        _fix.DEFAULT_SHELTER_GEOJSON = PLATFORM_ROOT / "qf" / "evidence" / "__no_such_shelters__.geojson"
        try:
            r = client.post("/v1/civildef/evac-plan", headers=hdr, json={})
        finally:
            _fix.DEFAULT_SHELTER_GEOJSON = _saved_path
        record("DEPENDENCY 缺避難所資料 → 503 DEMO_DATA_MISSING（非 500）",
               r.status_code == 503 and (r.json() or {}).get("code") == "DEMO_DATA_MISSING",
               "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))
        # 對照：還原路徑後同請求回 200（證明是缺檔關卡擋下，非其他原因）。
        r_ok = client.post("/v1/civildef/evac-plan", headers=hdr, json={})
        record("DEPENDENCY 對照：還原資料後同請求 → 200（證缺檔關卡承重）", r_ok.status_code == 200,
               "status=%s" % r_ok.status_code)

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for x in results if x[1]), len(results))
        out_f = (PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-CIVILDEF-EVAC-DEMO"
                 / "commands" / "verify-civildef-http-db-summary.txt")
        try:
            publish_evidence_text(
                out_f,
                summary + "\n產生時間(本機)：" + time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                evidence_root=PLATFORM_ROOT / "qf" / "evidence",
            )
        except EvidencePublishError as e:
            print("WARN 無法寫 summary: %s" % e, file=sys.stderr)
            ok = False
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
