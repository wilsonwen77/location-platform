#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T06C /v1/bindings HTTP＋真機 adapter 整合承重（FastAPI TestClient + 真庫）。

延續 T05 verify_assets_http.py：固定 digest postgis 容器（-p 映射）、套 0001-0009、seed 兩租戶，
starlette TestClient 實跑真鏈：HTTP Bearer→auth→per-request SET LOCAL app.*→FORCE RLS→
SqlBindingRepository→bindings application/domain→契約回應（Binding）。

承重（R1 退修後補齊）：
- 綁定 201＋Location；自然冪等（同 device+asset+role 重送→回原筆、不重複建；不依賴 Idempotency-Key 值）；
- 契約：Idempotency-Key 必填 UUID（缺→400）；bind_method 允許 admin；terminate 拒多餘欄位；
- primary 衝突 409；跨租戶 asset→404；識別碼情境外無法解析→404；
- valid_from 下界：未來生效的識別碼現在不被解析→404；
- site scope：site-pinned 情境無法解析他站 device 的識別碼→404；
- terminate 填 valid_until→200、再→409、解綁後重綁→201；HMAC 缺金鑰→503；無 token→401；
- RLS mutation（L）：關 asset_device_bindings RLS→A 情境穿透看見 B 的綁定→復原又看不到（成對）。

退出碼：全 PASS=0；任一 FAIL 或基礎設施問題=非零（fail-closed）。
"""
import os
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
HOST_PORT = int(os.environ.get("LOC_DB_PORT", "55434"))

ISS = "https://local-test-issuer.location.test"
AUD = "location-api"
SECRET = b"t06c-local-test-issuer-hs256-secret-DO-NOT-USE-IN-PROD"
KID = "t06c-test-key-1"
AUTHZ = 7
HMAC_KEY = b"t06c-binding-lookup-hmac-key-DO-NOT-USE-IN-PROD"

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
PA = "a0000000-0000-0000-0000-0000000000a1"
PB = "b0000000-0000-0000-0000-0000000000b1"
SITE_A1 = "50000000-0000-0000-0000-0000000000a1"
SITE_A2 = "50000000-0000-0000-0000-0000000000a2"
SITE_B1 = "50000000-0000-0000-0000-0000000000b1"
DEV_A = "d6000000-0000-0000-0000-0000000000a1"   # tenant A, site A1
DEV_A2 = "d6000000-0000-0000-0000-0000000000a2"  # tenant A, site A2（供 site scope 測試）
DEV_B = "d6000000-0000-0000-0000-0000000000b1"   # tenant B, site B1
ASSET_A = "a7000000-0000-0000-0000-0000000000a1"
ASSET_A2 = "a7000000-0000-0000-0000-0000000000a2"
ASSET_B = "a7000000-0000-0000-0000-0000000000b1"
BIND_X = "b8000000-0000-0000-0000-0000000000a9"      # 既有跨站 binding（asset A1 + device A2）供 site-scope 終止測試
CTX_A = "c0000000-0000-0000-0000-0000000a0001"       # PA, site NULL（全站）
CTX_A_PIN = "c0000000-0000-0000-0000-0000000a0002"   # PA, site SITE_A1（只 A1）
CTX_B = "c0000000-0000-0000-0000-0000000b0001"       # PB, site NULL

MAC_A = "AA:BB:CC:00:11:22"       # DEV_A ble_mac
MAC_A2 = "AA:BB:CC:00:22:33"      # DEV_A2 ble_mac（site A2）
MAC_B = "AA:BB:CC:00:33:44"       # DEV_B ble_mac（tenant B）
MAC_FUTURE = "AA:BB:CC:00:55:66"  # DEV_A ble_public_id，valid_from 未來
HASH_A = lookup_hash(HMAC_KEY, "ble_mac", MAC_A).hex()
HASH_A2 = lookup_hash(HMAC_KEY, "ble_mac", MAC_A2).hex()
HASH_B = lookup_hash(HMAC_KEY, "ble_mac", MAC_B).hex()
HASH_FUT = lookup_hash(HMAC_KEY, "ble_public_id", MAC_FUTURE).hex()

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


def run_as_api(cn, set_local, tail):
    full = "SET ROLE app_api; BEGIN; %s %s COMMIT;" % (set_local, tail)
    return sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-q",
               "-v", "ON_ERROR_STOP=1", "-tAc", full])


def last(s):
    xs = [x for x in s.strip().splitlines() if x.strip() != ""]
    return xs[-1] if xs else ""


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
    cn = "loc-t06c-bindings-http-%d" % int(time.time())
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
        record("migration 0001-0009 乾淨套用", True, "%d 檔" % len(files))

        rc, _, e = psql_script(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES
 ('{TA}','{INST}','tenantA','A'),('{TB}','{INST}','tenantB','B');
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name) VALUES
 ('{PA}','{INST}','{TA}','sub-A','Alice'),('{PB}','{INST}','{TB}','sub-B','Bob');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A1}','{INST}','{TA}','siteA1','Site A1'),('{SITE_A2}','{INST}','{TA}','siteA2','Site A2'),
 ('{SITE_B1}','{INST}','{TB}','siteB1','Site B1');
INSERT INTO active_contexts (id, installation_id, tenant_id, principal_id, site_id) VALUES
 ('{CTX_A}','{INST}','{TA}','{PA}',NULL),('{CTX_A_PIN}','{INST}','{TA}','{PA}','{SITE_A1}'),
 ('{CTX_B}','{INST}','{TB}','{PB}',NULL);
INSERT INTO assets (id, installation_id, tenant_id, site_id, asset_code, name, asset_type) VALUES
 ('{ASSET_A}','{INST}','{TA}','{SITE_A1}','AST-A','Asset A','equipment'),
 ('{ASSET_A2}','{INST}','{TA}','{SITE_A1}','AST-A2','Asset A2','equipment'),
 ('{ASSET_B}','{INST}','{TB}','{SITE_B1}','AST-B','Asset B','equipment');
INSERT INTO devices (id, installation_id, tenant_id, site_id, device_code) VALUES
 ('{DEV_A}','{INST}','{TA}','{SITE_A1}','SN-A'),('{DEV_A2}','{INST}','{TA}','{SITE_A2}','SN-A2'),
 ('{DEV_B}','{INST}','{TB}','{SITE_B1}','SN-B');
INSERT INTO device_identifiers (installation_id, tenant_id, device_id, identifier_type, normalized_value_hash, display_suffix, valid_from) VALUES
 ('{INST}','{TA}','{DEV_A}','ble_mac', decode('{HASH_A}','hex'), '1122', '2026-01-01T00:00:00+08:00'),
 ('{INST}','{TA}','{DEV_A2}','ble_mac', decode('{HASH_A2}','hex'), '2233', '2026-01-01T00:00:00+08:00'),
 ('{INST}','{TB}','{DEV_B}','ble_mac', decode('{HASH_B}','hex'), '3344', '2026-01-01T00:00:00+08:00'),
 ('{INST}','{TA}','{DEV_A}','ble_public_id', decode('{HASH_FUT}','hex'), '5566', '2099-01-01T00:00:00+08:00');
INSERT INTO asset_device_bindings (id, installation_id, tenant_id, asset_id, device_id, binding_role, bound_by, bind_method, verification) VALUES
 ('{BIND_X}','{INST}','{TA}','{ASSET_A2}','{DEV_A2}','primary_tag','{PA}','admin','{{}}'::jsonb);
""")
        record("seed 兩租戶（含 site A2/pinned ctx/未來識別碼/B 識別碼）", rc == 0,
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
        APINH = {"Authorization": "Bearer " + tok(issuer, PA, CTX_A_PIN, TA)}
        BH = {"Authorization": "Bearer " + tok(issuer, PB, CTX_B, TB)}

        def H(hdrs, idem=True):
            h = dict(hdrs)
            if idem:
                h["Idempotency-Key"] = str(_uuid.uuid4())
            return h

        def body(asset=ASSET_A, itype="ble_mac", ival=MAC_A, role="primary_tag", method="manual"):
            return {"asset_id": asset, "identifier_type": itype, "identifier_value": ival,
                    "binding_role": role, "bind_method": method}

        # HMAC 金鑰未注入→503。
        r = client_nokey.post("/v1/bindings", headers=H(AH), json=body())
        record("DENY HMAC 金鑰未注入 → 503 CONFIG_MISSING",
               r.status_code == 503 and (r.json() or {}).get("code") == "CONFIG_MISSING", "status=%s" % r.status_code)

        # 無 token → 401。
        r = client.post("/v1/bindings", headers=H({}), json=body())
        record("DENY 無 token → 401", r.status_code == 401, "status=%s" % r.status_code)

        # 契約：Idempotency-Key 必填 → 缺 → 400。
        r = client.post("/v1/bindings", headers=AH, json=body())
        record("DENY 缺 Idempotency-Key → 400 VALIDATION_FAILED（契約必填）",
               r.status_code == 400 and (r.json() or {}).get("code") == "VALIDATION_FAILED", "status=%s" % r.status_code)
        r = client.post("/v1/bindings", headers={**AH, "Idempotency-Key": "not-a-uuid"}, json=body())
        record("DENY Idempotency-Key 非 UUID → 400", r.status_code == 400, "status=%s" % r.status_code)

        # ALLOW 建綁 → 201。
        r = client.post("/v1/bindings", headers=H(AH), json=body())
        b1 = r.json() if r.status_code == 201 else {}
        bid1 = b1.get("id", "")
        shape_ok = set(b1.keys()) >= {"id", "asset_id", "device_id", "binding_role", "valid_from", "bind_method"}
        record("ALLOW A POST /v1/bindings → 201、device=DEV_A/asset=ASSET_A",
               r.status_code == 201 and shape_ok and b1.get("device_id") == DEV_A and b1.get("asset_id") == ASSET_A,
               "status=%s" % r.status_code)
        record("create binding → Location header",
               r.headers.get("location", "").endswith("/v1/bindings/" + bid1) if bid1 else False)

        # 自然冪等：不同 Idempotency-Key、同 device+asset+role → 回原筆（不重複建）。
        r = client.post("/v1/bindings", headers=H(AH), json=body())
        record("自然冪等：同綁定重送（不同 idem key）→ 201 回原筆（id 不變）",
               r.status_code == 201 and (r.json() or {}).get("id") == bid1, "same=%s" % ((r.json() or {}).get("id") == bid1))

        # 契約：bind_method=admin 允許 → 201（companion_mobile 避開 primary 衝突）。
        r = client.post("/v1/bindings", headers=H(AH), json=body(role="companion_mobile", method="admin"))
        record("ALLOW bind_method=admin（契約允許）→ 201",
               r.status_code == 201 and (r.json() or {}).get("binding_role") == "companion_mobile", "status=%s" % r.status_code)

        # primary 衝突 → 409。
        r = client.post("/v1/bindings", headers=H(AH), json=body(asset=ASSET_A2))
        record("DENY DEV_A 第二 asset primary_tag → 409 BINDING_CONFLICT",
               r.status_code == 409 and (r.json() or {}).get("code") == "BINDING_CONFLICT", "status=%s" % r.status_code)

        # 跨租戶 asset → 404。
        r = client.post("/v1/bindings", headers=H(AH), json=body(asset=ASSET_B, role="tracker" if False else "companion_mobile"))
        record("DENY A 綁 B 的 asset（跨租戶）→ 404", r.status_code == 404, "status=%s" % r.status_code)

        # 識別碼情境外（B 用 A 的 MAC）→ 404。
        r = client.post("/v1/bindings", headers=H(BH), json=body(asset=ASSET_B))
        record("DENY B 情境用 A 的識別碼（RLS）→ 404", r.status_code == 404, "status=%s" % r.status_code)

        # valid_from 下界：未來生效的識別碼現在不被解析 → 404。
        r = client.post("/v1/bindings", headers=H(AH), json=body(itype="ble_public_id", ival=MAC_FUTURE, role="companion_mobile"))
        record("DENY 未來生效識別碼（valid_from>now）現在不解析 → 404（valid_from 下界）", r.status_code == 404, "status=%s" % r.status_code)

        # site scope：pinned A1 情境解析 DEV_A2（site A2）的識別碼 → 404（device 不在 pinned site）。
        r = client.post("/v1/bindings", headers=H(APINH), json=body(asset=ASSET_A2, ival=MAC_A2, role="companion_mobile"))
        record("DENY pinned-A1 情境用 A2 站 device 的識別碼 → 404（site scope）", r.status_code == 404, "status=%s" % r.status_code)

        # 契約子集收斂。
        for lbl, bd in (("role=tracker", body(role="tracker")), ("method=import", body(method="import")),
                        ("itype=imei", body(itype="imei", ival="351234567890123"))):
            r = client.post("/v1/bindings", headers=H(AH), json=bd)
            record("DENY 契約子集外 %s → 400" % lbl,
                   r.status_code == 400 and (r.json() or {}).get("code") == "VALIDATION_FAILED", "status=%s" % r.status_code)

        # terminate：Idempotency-Key 必填（缺→400）；拒多餘欄位；→200；再→409；不存在→404；reason 過短→400。
        r = client.post("/v1/bindings/%s:terminate" % bid1, headers=AH, json={"reason": "no idem"})
        record("DENY terminate 缺 Idempotency-Key → 400（契約必填）",
               r.status_code == 400 and (r.json() or {}).get("code") == "VALIDATION_FAILED", "status=%s" % r.status_code)
        r = client.post("/v1/bindings/%s:terminate" % bid1, headers=H(AH), json={"reason": "device returned", "evil": 1})
        record("DENY terminate 多餘欄位 → 400（additionalProperties:false）",
               r.status_code == 400 and (r.json() or {}).get("code") == "VALIDATION_FAILED", "status=%s" % r.status_code)
        # site scope：pinned-A1 終止既有「device 在 A2」的 binding（BIND_X）→ 404（device 不在 scope）。
        r = client.post("/v1/bindings/%s:terminate" % BIND_X, headers=H(APINH), json={"reason": "cross-site"})
        record("DENY pinned-A1 終止 device 在 A2 的既有 binding → 404（device site scope）",
               r.status_code == 404, "status=%s" % r.status_code)
        r = client.post("/v1/bindings/%s:terminate" % bid1, headers=H(AH), json={"reason": "device returned"})
        bt = r.json() if r.status_code == 200 else {}
        record("ALLOW terminate → 200、valid_until 已填",
               r.status_code == 200 and bt.get("valid_until") not in (None, ""), "status=%s" % r.status_code)
        r = client.post("/v1/bindings/%s:terminate" % bid1, headers=H(AH), json={"reason": "retry terminate"})
        record("DENY 再 terminate 已解綁 → 409", r.status_code == 409, "status=%s" % r.status_code)
        r = client.post("/v1/bindings/%s:terminate" % "b8000000-0000-0000-0000-00000000dead",
                        headers=H(AH), json={"reason": "no such binding"})
        record("DENY terminate 不存在 → 404", r.status_code == 404, "status=%s" % r.status_code)
        r = client.post("/v1/bindings/%s:terminate" % bid1, headers=H(AH), json={"reason": "x"})
        record("DENY terminate reason 過短 → 400", r.status_code == 400, "status=%s" % r.status_code)

        # 解綁後重綁 primary_tag → 201（partial unique 釋放）。
        r = client.post("/v1/bindings", headers=H(AH), json=body())
        b3 = r.json() if r.status_code == 201 else {}
        record("解綁後重綁 DEV_A+ASSET_A primary_tag → 201（新 id）",
               r.status_code == 201 and b3.get("id") not in ("", bid1), "newid=%s" % (b3.get("id") != bid1))

        # ── RLS mutation（L；DB 層成對承重，承 T06A 於整合容器再證）────────
        # 先讓 B 建一筆綁定（B 情境）。
        r = client.post("/v1/bindings", headers=H(BH), json=body(asset=ASSET_B, ival=MAC_B))
        record("前置：B 情境建自己的綁定 → 201", r.status_code == 201, "status=%s" % r.status_code)
        CTX_A_SQL = "SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s';" % (INST, TA)
        _, ca, _ = run_as_api(cn, CTX_A_SQL, "SELECT count(*) FROM asset_device_bindings WHERE tenant_id='%s';" % TB)
        record("RLS：A 情境看不到 B 的綁定（0）", last(ca) == "0", "A見B=" + last(ca))
        try:
            rc_dis, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                               "ALTER TABLE asset_device_bindings DISABLE ROW LEVEL SECURITY"])
            record("mutation 前置：關閉 asset_device_bindings RLS", rc_dis == 0)
            _, cap, _ = run_as_api(cn, CTX_A_SQL, "SELECT count(*) FROM asset_device_bindings WHERE tenant_id='%s';" % TB)
            record("MUTATION 關 RLS → A 情境穿透看見 B 的綁定（>=1）（證明 RLS 承重）", last(cap) != "0" and last(cap) != "",
                   "A見B=" + last(cap))
        finally:
            rc_en, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                              "ALTER TABLE asset_device_bindings ENABLE ROW LEVEL SECURITY"])
            rc_fc, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                              "ALTER TABLE asset_device_bindings FORCE ROW LEVEL SECURITY"])
            record("finally 復原 RLS（ENABLE+FORCE）", rc_en == 0 and rc_fc == 0)
        _, ca2, _ = run_as_api(cn, CTX_A_SQL, "SELECT count(*) FROM asset_device_bindings WHERE tenant_id='%s';" % TB)
        record("復原後 → A 又看不到 B 的綁定（0）（承重對照閉合）", last(ca2) == "0", "A見B=" + last(ca2))

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for x in results if x[1]), len(results))
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-T06C" / "commands" / "verify-bindings-http-summary.txt"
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
        sh(["docker", "rm", "-f", cn])


if __name__ == "__main__":
    sys.exit(main())
