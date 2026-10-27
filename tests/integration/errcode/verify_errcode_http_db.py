#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-ERRCODE-BEHAVIOR 全行為級錯誤碼一致性承重（FastAPI TestClient + 真庫）。

目的（收 R-ERRCODE-TESTGUARD-SCOPE）：卡B 的源碼正則測試抓不到間接常數/動態/手組 JSON 回傳點。
本測試改走「行為級」——起真 DB＋真 API，對 PLATFORM-ERRCODE 收錄 7 碼各觸發實際回應，
執行期讀 packages/contracts/errors/catalog.yaml 取每碼 http_status，斷言『實際回傳 HTTP 狀態＋Problem.code＝catalog』。
因此實作把任一碼回傳狀態改錯（含 pos_api.HTTP_* 間接常數、mapped[0] 動態、手組 JSON 三種路徑），本測試必 fail。

7 碼觸發（各打真端點）：
- VALIDATION_FAILED 400：GET /v1/positions/latest?site_id=非UUID（routes_positions pos_api.HTTP_VALIDATION_FAILED 間接常數）。
- VALIDATION_FAILED 400（手組 JSON 路徑）：POST /v1/observations:batch 全筆無效（routes_observations 手組 Problem）。
- PAYLOAD_TOO_LARGE 413：POST /v1/observations:batch >100 筆（routes_observations mapped[0] 動態狀態）。
- OBSERVATION_INVALID 422：POST partial batch → item_errors[].code=OBSERVATION_INVALID、status=422（ingestion item_error_to_problem）。
- NOT_FOUND 404：GET /v1/assets/{不存在 UUID}（routes_resources）。
- CONFIG_MISSING 503：app（未注入 binding HMAC 金鑰）POST /v1/bindings（routes_bindings fail-closed）。
- BINDING_CONFLICT 409：同 device 第二個 asset primary_tag（routes_bindings）。
- ASSET_CODE_CONFLICT 409：POST /v1/assets 同 site 重複 asset_code（routes_resources）。

退出碼：全 PASS=0；任一 FAIL 或基礎設施問題=非零（fail-closed）。
"""
import os
import re
import subprocess
import sys
import time
import uuid as _uuid
from pathlib import Path

for _stream in ("stdout", "stderr"):
    try:
        getattr(sys, _stream).reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

HERE = Path(__file__).resolve().parent
PLATFORM_ROOT = HERE.parents[2]
MIG_DIR = PLATFORM_ROOT / "infra" / "migrations"
CATALOG = PLATFORM_ROOT / "packages" / "contracts" / "errors" / "catalog.yaml"
sys.path.insert(0, str(PLATFORM_ROOT))
sys.path.insert(0, str(PLATFORM_ROOT / "apps" / "api-host" / "src"))

from scripts.evidence_output import EvidencePublishError, publish_evidence_text  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from api_host.main import create_app  # noqa: E402
from api_host.security import AuthConfig, NoRevocation, StaticAuthz, SingleKeySecrets, SystemClock  # noqa: E402
from modules.bindings.domain import lookup_hash  # noqa: E402
from modules.identity.issuer import IssuerConfig, LocalTestIssuer  # noqa: E402

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"
HOST_PORT = int(os.environ.get("LOC_DB_PORT", "55436"))

ISS = "https://local-test-issuer.location.test"
AUD = "location-api"
SECRET = b"errcode-behavior-local-test-issuer-hs256-secret-DO-NOT-USE-IN-PROD"
KID = "errcode-behavior-test-key-1"
AUTHZ = 7
HMAC_KEY = b"errcode-behavior-binding-lookup-hmac-key-DO-NOT-USE-IN-PROD"

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
PA = "a0000000-0000-0000-0000-0000000000a1"
SITE_A1 = "50000000-0000-0000-0000-0000000000a1"
DEV_A = "d9000000-0000-0000-0000-0000000000a1"
DEV_A_NB = "d9000000-0000-0000-0000-0000000000a2"
ASSET_A = "a9000000-0000-0000-0000-0000000000a1"
ASSET_A2 = "a9000000-0000-0000-0000-0000000000a2"
CTX_A = "c0000000-0000-0000-0000-0000000a0001"
MAC_A = "AA:BB:CC:09:11:22"
HASH_A = lookup_hash(HMAC_KEY, "ble_mac", MAC_A).hex()
OBS_AT = "2026-10-15T08:00:00+00:00"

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


def parse_catalog_status(text_in):
    """由 catalog.yaml 擷取 code→http_status（執行期讀，當作 impl↔catalog 比對的權威）。"""
    out = {}
    cur = None
    for line in text_in.splitlines():
        m = re.match(r"^  ([A-Z_]+):\s*$", line)
        if m:
            cur = m.group(1)
            continue
        m2 = re.match(r"^    http_status:\s*(\d{3})\s*$", line)
        if m2 and cur is not None:
            out[cur] = int(m2.group(1))
            cur = None
    return out


def tok(issuer, sub, ctx, tenant):
    return issuer.mint_access_token(
        sub=sub, sid="s-" + ctx[-6:], jti="j-" + ctx[-6:], installation_id=INST,
        brand_id="brand-1", tenant_id=tenant, active_context_id=ctx,
        organization_id="org-1", membership_id="mem-" + sub[:6], authz_version=AUTHZ)


def obs(oid, seq, source="gps", at=OBS_AT, **over):
    base = {"id": oid, "sequence_no": seq, "source_type": source, "observed_at": at,
            "simulated": False, "latitude": 25.0, "longitude": 121.5}
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


def batch(bid, dev=DEV_A_NB, items=None, start=0, end=10, sent="2026-10-15T08:00:01+00:00"):
    return {"batch_id": bid, "device_id": dev, "sent_at": sent,
            "sequence_start": start, "sequence_end": end,
            "observations": items if items is not None else [obs("91111111-1111-1111-1111-111111111111", 0)]}


def main():
    cat_status = parse_catalog_status(CATALOG.read_text(encoding="utf-8"))
    need = ["VALIDATION_FAILED", "PAYLOAD_TOO_LARGE", "OBSERVATION_INVALID", "NOT_FOUND",
            "CONFIG_MISSING", "BINDING_CONFLICT", "ASSET_CODE_CONFLICT"]
    missing = [c for c in need if c not in cat_status]
    record("catalog 載入 7 收錄碼 http_status", not missing,
           "missing=%s map=%s" % (missing, {c: cat_status.get(c) for c in need}))
    if missing:
        return 2

    cn = "loc-errcode-behavior-%d" % int(time.time())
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
        record("migration 乾淨套用", True, "%d 檔" % len(files))

        rc, _, e = psql_script(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES ('{TA}','{INST}','tenantA','A');
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name) VALUES ('{PA}','{INST}','{TA}','sub-A','Alice');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES ('{SITE_A1}','{INST}','{TA}','siteA1','Site A1');
INSERT INTO active_contexts (id, installation_id, tenant_id, principal_id, site_id) VALUES ('{CTX_A}','{INST}','{TA}','{PA}',NULL);
INSERT INTO assets (id, installation_id, tenant_id, site_id, asset_code, name, asset_type) VALUES
 ('{ASSET_A}','{INST}','{TA}','{SITE_A1}','AST-A','Asset A','equipment'),
 ('{ASSET_A2}','{INST}','{TA}','{SITE_A1}','AST-A2','Asset A2','equipment');
INSERT INTO devices (id, installation_id, tenant_id, site_id, device_code) VALUES
 ('{DEV_A}','{INST}','{TA}','{SITE_A1}','SN-A'),('{DEV_A_NB}','{INST}','{TA}','{SITE_A1}','SN-A-NB');
INSERT INTO device_identifiers (installation_id, tenant_id, device_id, identifier_type, normalized_value_hash, display_suffix, valid_from) VALUES
 ('{INST}','{TA}','{DEV_A}','ble_mac', decode('{HASH_A}','hex'), '1122', '2026-01-01T00:00:00+08:00');
""")
        record("seed 單租戶（assets×2／devices／device_identifier）", rc == 0,
               (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        dsn = "postgresql+psycopg2://%s:%s@127.0.0.1:%d/%s" % (PGUSER, PGPW, HOST_PORT, PGDB)
        common = dict(auth=AuthConfig(iss=ISS, aud=AUD, secret=SECRET, kid=KID),
                      clock=SystemClock(), secrets=SingleKeySecrets(SECRET, KID),
                      revocation=NoRevocation(), authz=StaticAuthz(AUTHZ))
        app = create_app(dsn=dsn, bindings_hmac_key=HMAC_KEY, **common)
        app_nokey = create_app(dsn=dsn, **common)
        ready = False
        for _ in range(30):
            try:
                with app.state.engine.connect() as c:
                    c.execute(text("SELECT 1"))
                ready = True
                break
            except Exception:
                time.sleep(1)
        record("host 連線就緒", ready)
        if not ready:
            return 2

        issuer = LocalTestIssuer(IssuerConfig(iss=ISS, aud=AUD, secret=SECRET, kid=KID),
                                 now_epoch=SystemClock().now_epoch)
        client = TestClient(app, raise_server_exceptions=False)
        client_nokey = TestClient(app_nokey, raise_server_exceptions=False)
        AH = {"Authorization": "Bearer " + tok(issuer, PA, CTX_A, TA)}

        def H(hdrs, idem=True):
            h = dict(hdrs)
            if idem:
                h["Idempotency-Key"] = str(_uuid.uuid4())
            return h

        def assert_code(label, status, code, expected_code, note=""):
            exp = cat_status[expected_code]
            ok = (status == exp) and (code == expected_code)
            record("%s → %d %s（catalog=%d）" % (label, status, code, exp),
                   ok, ("實回=%d/%s 期望=%d/%s %s" % (status, code, exp, expected_code, note)) if not ok else note)

        # 1) VALIDATION_FAILED（positions 間接常數 pos_api.HTTP_VALIDATION_FAILED）
        r = client.get("/v1/positions/latest?site_id=not-a-uuid", headers=AH)
        j = r.json() if r.headers.get("content-type", "").startswith("application/problem") or r.status_code >= 400 else {}
        assert_code("[路徑1 間接常數] GET /v1/positions/latest?site_id=壞", r.status_code, j.get("code"), "VALIDATION_FAILED")

        # 2) VALIDATION_FAILED（observations 全無效＝手組 JSON Problem）
        r = client.post("/v1/observations:batch", headers=H(AH),
                        json=batch("c9000000-0000-0000-0000-0000000000c1",
                                   items=[obs("97000000-0000-0000-0000-0000000000a1", 0, source="laser"),
                                          obs("97000000-0000-0000-0000-0000000000a2", 1, source="bogus")]))
        j = r.json() if r.status_code >= 400 else {}
        assert_code("[路徑3 手組JSON] POST observations 全無效", r.status_code, j.get("code"), "VALIDATION_FAILED")

        # 3) PAYLOAD_TOO_LARGE（observations >100＝mapped[0] 動態狀態）
        big = [obs("96000000-0000-0000-0000-%012d" % i, i) for i in range(101)]
        r = client.post("/v1/observations:batch", headers=H(AH),
                        json=batch("c9000000-0000-0000-0000-0000000000c2", items=big, end=200))
        j = r.json() if r.status_code >= 400 else {}
        assert_code("[路徑2 動態mapped[0]] POST observations >100 筆", r.status_code, j.get("code"), "PAYLOAD_TOO_LARGE")

        # 4) OBSERVATION_INVALID（partial batch item_error；Problem.status=422）
        r = client.post("/v1/observations:batch", headers=H(AH),
                        json=batch("c9000000-0000-0000-0000-0000000000c3",
                                   items=[obs("95000000-0000-0000-0000-0000000000a1", 0),
                                          obs("95000000-0000-0000-0000-0000000000a2", 1, source="laser")]))
        j = r.json() if r.status_code == 202 else {}
        ie = (j.get("item_errors") or [{}])[0]
        exp = cat_status["OBSERVATION_INVALID"]
        ok = (r.status_code == 202 and j.get("status") == "partial"
              and ie.get("code") == "OBSERVATION_INVALID" and ie.get("status") == exp)
        record("[item_error] partial batch item_errors[].code=OBSERVATION_INVALID、status=%d（catalog）" % exp,
               ok, "http=%s item=%s/%s" % (r.status_code, ie.get("code"), ie.get("status")))

        # 5) NOT_FOUND（resources getAsset 不存在）
        r = client.get("/v1/assets/%s" % "99999999-9999-9999-9999-999999999999", headers=AH)
        j = r.json() if r.status_code >= 400 else {}
        assert_code("GET /v1/assets/{不存在}", r.status_code, j.get("code"), "NOT_FOUND")

        # 6) CONFIG_MISSING（bindings 未注入 HMAC 金鑰 fail-closed）
        r = client_nokey.post("/v1/bindings", headers=H(AH),
                              json={"asset_id": ASSET_A, "identifier_type": "ble_mac",
                                    "identifier_value": MAC_A, "binding_role": "primary_tag", "bind_method": "manual"})
        j = r.json() if r.status_code >= 400 else {}
        assert_code("POST /v1/bindings（無 HMAC 金鑰）", r.status_code, j.get("code"), "CONFIG_MISSING")

        # 7) BINDING_CONFLICT（同 device 第二 asset primary_tag）
        bd = lambda asset: {"asset_id": asset, "identifier_type": "ble_mac",
                            "identifier_value": MAC_A, "binding_role": "primary_tag", "bind_method": "manual"}
        r = client.post("/v1/bindings", headers=H(AH), json=bd(ASSET_A))
        record("前置：DEV_A+ASSET_A primary_tag → 201", r.status_code == 201, "status=%s" % r.status_code)
        r = client.post("/v1/bindings", headers=H(AH), json=bd(ASSET_A2))
        j = r.json() if r.status_code >= 400 else {}
        assert_code("POST /v1/bindings 同 device 第二 asset primary", r.status_code, j.get("code"), "BINDING_CONFLICT")

        # 8) ASSET_CODE_CONFLICT（同 site 重複 asset_code）
        dup = {"site_id": SITE_A1, "asset_code": "AST-DUP", "name": "Dup", "asset_type": "equipment"}
        r = client.post("/v1/assets", headers=AH, json=dup)
        record("前置：POST /v1/assets AST-DUP → 201", r.status_code == 201, "status=%s" % r.status_code)
        r = client.post("/v1/assets", headers=AH, json=dup)
        j = r.json() if r.status_code >= 400 else {}
        assert_code("POST /v1/assets 重複 asset_code", r.status_code, j.get("code"), "ASSET_CODE_CONFLICT")

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for x in results if x[1]), len(results))
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-ERRCODE-BEHAVIOR" / "commands" / "verify-errcode-http-summary.txt"
        try:
            publish_evidence_text(
                out_f,
                summary + "\n產生時間(本機)：" + time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                evidence_root=PLATFORM_ROOT / "qf" / "evidence",
            )
        except EvidencePublishError as ex:
            print("WARN 無法寫 summary: %s" % ex, file=sys.stderr)
            ok = False
        print("\n" + summary, flush=True)
        return 0 if ok else 1
    finally:
        sh(["docker", "rm", "-f", cn])


if __name__ == "__main__":
    sys.exit(main())
