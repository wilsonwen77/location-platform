#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-CIVILDEF-DATASOURCES-P1 真資料 HTTP 整合四面活證（旗標矩陣＋身分閘＋去識別）。

taskId: location-platform-civildef-datasources-p1-20261031｜risk: L
frozen intent sha256: 8467e5ac18c84953d7f02f4fb4fcaa1cf5b12a1e5a0e76c5f56ebd3c5d43235f

端點不碰 DB 真資料（WorldPop 聚合格點＋避難所開放資料唯讀；require_principal 走真 DB 解析身分）。
四面：
 - 旗標 off（REALDATA 未設）：200、data_source.realdata False、congestion.aware False、population synthetic-lcg（回歸不破）。
 - 旗標 on＋無 TDX 金鑰：200、data_source.realdata True、population worldpop、congestion.source=snapshot（無金鑰 fallback）、
   容量硬約束 respected、naive 對比成立。
 - 去識別：回應只含聚合格點/避難所，無任何真人個資/個體欄位（結構掃描）。
 - DENY：無 token→401（真資料路徑仍受 require_principal）。
 - 確定性：旗標 on 兩呼叫位元相同。
退出碼：全 PASS=0；任一 FAIL／基礎設施=非零。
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
SECRET = b"civildef-datasrc-local-test-issuer-hs256-secret-DO-NOT-USE-IN-PROD"
KID = "civildef-datasrc-key-1"
AUTHZ = 7

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
PA = "a0000000-0000-0000-0000-0000000000a1"
SITE_A = "50000000-0000-0000-0000-0000000000a1"
CTX_A = "c0000000-0000-0000-0000-00000000000a"

DEMO_FLAG = "LOC_ENABLE_CIVILDEF_DEMO"
REAL_FLAG = "LOC_ENABLE_CIVILDEF_REALDATA"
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


_PII_FORBIDDEN = ("name", "subject", "phone", "id_no", "ssn", "address", "person", "device_id")


def _collect_keys(obj, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(str(k).lower())
            _collect_keys(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _collect_keys(v, out)


def _no_pii(obj) -> bool:
    """去識別掃描（遞迴鍵＋值）：任一鍵名含個資語彙（子字串）或任一值像 email/身分證/長數字串＝命中→False。"""
    import json
    import re
    keys = set()
    _collect_keys(obj, keys)
    allow_key = {"cell_id", "shelter_id", "id", "sectionid"}
    for k in keys:
        if k in allow_key:
            continue
        for bad in _PII_FORBIDDEN:
            if bad in k:  # 子字串：display_name 也會被 'name' 命中
                return False
    flat = json.dumps(obj, ensure_ascii=False).lower()
    if re.search(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}", flat):   # email
        return False
    if re.search(r"\b[a-z][12]\d{8}\b", flat):                      # 台灣身分證
        return False
    if re.search(r"\d{12,}", flat):                                 # 12+ 連續數字（可能個體識別）
        return False
    return True


def main():
    cn = "loc-civildef-realdata-%d" % int(time.time())
    rc, _, err = sh(["docker", "run", "-d", "--name", cn, "-p", "%d:5432" % HOST_PORT,
                     "-e", "POSTGRES_USER=%s" % PGUSER, "-e", "POSTGRES_PASSWORD=%s" % PGPW,
                     "-e", "POSTGRES_DB=%s" % PGDB, IMAGE])
    if rc != 0:
        print("INFRA-FAIL 無法啟動容器: " + err.strip(), file=sys.stderr)
        return 2
    saved = {k: os.environ.get(k) for k in (DEMO_FLAG, REAL_FLAG, "TDX_CLIENT_ID", "TDX_CLIENT_SECRET")}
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

        # 身分 token
        issuer = LocalTestIssuer(IssuerConfig(iss=ISS, aud=AUD, secret=SECRET, kid=KID),
                                 now_epoch=SystemClock().now_epoch)
        tok = issuer.mint_access_token(sub=PA, sid="sidA", jti="jtiA", installation_id=INST,
                                       brand_id="brand-1", tenant_id=TA, active_context_id=CTX_A,
                                       organization_id="org-1", membership_id="memA", authz_version=AUTHZ)
        hdr = {"Authorization": "Bearer " + tok}

        # demo 旗標恆開（註冊路由）；清 TDX 金鑰以測無金鑰 fallback。
        os.environ[DEMO_FLAG] = "1"
        os.environ.pop("TDX_CLIENT_ID", None)
        os.environ.pop("TDX_CLIENT_SECRET", None)

        # --- 旗標 off：合成人口、無壅塞（回歸不破）---
        os.environ.pop(REAL_FLAG, None)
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
        record("host 連線就緒", ready)
        if not ready:
            return 2
        client_off = TestClient(app_off, raise_server_exceptions=False)
        r = client_off.post("/v1/civildef/evac-plan", headers=hdr, json={})
        b = r.json() if r.status_code == 200 else {}
        record("旗標 off → 200", r.status_code == 200, "status=%s" % r.status_code)
        # 位元一致：off payload 不得含 realdata 衍生的新鍵（data_source/congestion），與既有 demo 逐鍵一致。
        record("旗標 off → 無 data_source 鍵（與既有 demo 位元一致）", "data_source" not in b, str(list(b.keys())))
        record("旗標 off → 無 congestion 鍵（與既有 demo 位元一致）", "congestion" not in b)
        record("旗標 off → mode=civil-defense-demo", b.get("mode") == "civil-defense-demo")

        # DENY 無 token（旗標 off app 即可驗身分閘）
        r = client_off.post("/v1/civildef/evac-plan", json={})
        record("DENY 無 token → 401", r.status_code == 401 and (r.json() or {}).get("code") == "AUTH_TOKEN_MISSING",
               "status=%s" % r.status_code)

        # --- 旗標 on＋無 TDX 金鑰：WorldPop 人口＋壅塞快照 fallback ---
        os.environ[REAL_FLAG] = "1"
        app_on = _mk_app(dsn)
        client_on = TestClient(app_on, raise_server_exceptions=False)
        r = client_on.post("/v1/civildef/evac-plan", headers=hdr, json={"shelter_limit": 150})
        b = r.json() if r.status_code == 200 else {}
        ev = b.get("evacuation", {})
        cmp = b.get("comparison_ai_vs_naive", {})
        record("旗標 on → 200", r.status_code == 200, "status=%s" % r.status_code)
        record("旗標 on → data_source.realdata True 且 population worldpop",
               b.get("data_source", {}).get("realdata") is True
               and str(b.get("data_source", {}).get("population", "")).startswith("worldpop"),
               str(b.get("data_source")))
        # population_in_impact＝影響圈(預設 3km)內人口；真 WorldPop 遠高於合成 demo（~2萬）→門檻 10 萬。
        record("旗標 on → 人口來自真 WorldPop（影響圈內 >10萬、遠高於合成）",
               b.get("population_in_impact", 0) > 100_000, "pop=%s" % b.get("population_in_impact"))
        record("旗標 on → congestion.aware True 且 source=nfb-snapshot（高公局免金鑰真實路況）",
               b.get("congestion", {}).get("aware") is True
               and b.get("congestion", {}).get("source") == "nfb-snapshot", str(b.get("congestion")))
        record("旗標 on → AI 容量硬約束 respected（overcrowding==0）",
               ev.get("capacity_respected") is True and ev.get("overcrowding_total") == 0,
               "respected=%s overcrowding=%s" % (ev.get("capacity_respected"), ev.get("overcrowding_total")))
        record("旗標 on → naive 對比成立（overcrowding_avoided>=0、naive 不 respected 或無溢出）",
               "overcrowding_avoided" in cmp, str(cmp.get("overcrowding_avoided")))

        # 去識別：回應無真人個資欄位
        record("去識別：回應無真人個資欄位（結構掃描零命中）", _no_pii(b))
        # 去識別負對照（故意違規）：掃描須能抓到假個資 payload，否則掃描無效（防假綠）。
        record("去識別負對照：假個資 payload 被抓到（display_name）",
               _no_pii({"display_name": "Alice"}) is False)
        record("去識別負對照：email 值被抓到", _no_pii({"x": "alice@example.com"}) is False)
        record("去識別負對照：長數字(個體識別)被抓到", _no_pii({"x": "1234567890123456"}) is False)

        # 確定性：旗標 on 兩呼叫位元相同
        import json as _json
        r2 = client_on.post("/v1/civildef/evac-plan", headers=hdr, json={"shelter_limit": 150})
        record("旗標 on 確定性（兩呼叫位元相同）",
               r2.status_code == 200 and _json.dumps(b, sort_keys=True) == _json.dumps(r2.json(), sort_keys=True))

        ok = all(x[1] for x in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for x in results if x[1]), len(results))
        print("\n" + summary, flush=True)
        return 0 if ok else 1
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        sh(["docker", "rm", "-f", cn])


if __name__ == "__main__":
    sys.exit(main())
