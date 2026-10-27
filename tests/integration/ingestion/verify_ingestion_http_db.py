#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T07C /v1/observations:batch HTTP＋真機 adapter 整合承重（FastAPI TestClient + 真庫）。

延續 T06C verify_bindings_http_db.py：固定 digest postgis 容器、套 0001-0010、seed 兩租戶，
starlette TestClient 實跑真鏈：HTTP Bearer→auth→per-request SET LOCAL app.*→FORCE RLS→
SqlObservationStore→ingestion application/domain→契約回應（ObservationBatchAccepted）。

承重：
- 202 accepted：兩筆有效觀測落庫（observation_batches 1＋observations 2），asset_id 由 primary_tag 綁定於
  observed_at 解析回填；observed_at 路由至 observations_2026_10 分割（tableoid 證）。
- 冪等重放：同 batch（同 body）重送→202、不重複寫（count 不變）。
- 冪等衝突：同 batch_id 異 body→409 INGEST_IDEMPOTENCY_CONFLICT。
- 部分接受：1 有效 1 無效→202 partial、item_errors 為契約 Problem（type/title/status/code/trace_id）。
- 無綁定 device：asset_id 留 NULL、仍 202。
- DENY：無 token→401；缺/非 UUID Idempotency-Key→400；封套非法→400；>100→413；device 不在情境→403。
- RLS mutation（L）：關 observations RLS→A 情境穿透看見 B 的觀測→復原又看不到（成對）。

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

from api_host.main import create_app  # noqa: E402
from api_host.security import AuthConfig, NoRevocation, StaticAuthz, SingleKeySecrets, SystemClock  # noqa: E402
from modules.identity.issuer import IssuerConfig, LocalTestIssuer  # noqa: E402

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"
HOST_PORT = int(os.environ.get("LOC_DB_PORT", "55435"))

ISS = "https://local-test-issuer.location.test"
AUD = "location-api"
SECRET = b"t07c-local-test-issuer-hs256-secret-DO-NOT-USE-IN-PROD"
KID = "t07c-test-key-1"
AUTHZ = 7

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
PA = "a0000000-0000-0000-0000-0000000000a1"
PB = "b0000000-0000-0000-0000-0000000000b1"
SITE_A1 = "50000000-0000-0000-0000-0000000000a1"
SITE_A2 = "50000000-0000-0000-0000-0000000000a2"
SITE_B1 = "50000000-0000-0000-0000-0000000000b1"
DEV_A = "d7000000-0000-0000-0000-0000000000a1"    # tenant A, site A1, 有 primary_tag 綁定
DEV_A_NB = "d7000000-0000-0000-0000-0000000000a2"  # tenant A, site A1, 無綁定
DEV_A_S2 = "d7000000-0000-0000-0000-0000000000a3"  # tenant A, site A2（供 site scope 測試）
DEV_B = "d7000000-0000-0000-0000-0000000000b1"    # tenant B
ASSET_A = "a7000000-0000-0000-0000-0000000000a1"
BIND_A = "b8000000-0000-0000-0000-0000000000a1"
CTX_A = "c0000000-0000-0000-0000-0000000a0001"    # PA, site NULL（全站）
CTX_A_PIN = "c0000000-0000-0000-0000-0000000a0002"  # PA, site SITE_A1（只 A1）
CTX_B = "c0000000-0000-0000-0000-0000000b0001"    # PB, site NULL

OBS_AT = "2026-10-15T08:00:00+00:00"   # 落 observations_2026_10 分割、晚於綁定 valid_from、早於 now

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


def obs(oid, seq, source="gps", at=OBS_AT, **over):
    base = {"id": oid, "sequence_no": seq, "source_type": source, "observed_at": at,
            "simulated": False, "latitude": 25.0, "longitude": 121.5}
    base.update(over)
    # 契約無 nullable 欄位：以 None 表「省略該鍵」（非送顯式 null，顯式 null 由 domain 單元測試另測）。
    return {k: v for k, v in base.items() if v is not None}


def batch(bid, dev=DEV_A, items=None, start=0, end=10, sent="2026-10-15T08:00:01+00:00"):
    return {"batch_id": bid, "device_id": dev, "sent_at": sent,
            "sequence_start": start, "sequence_end": end,
            "observations": items if items is not None else [obs("11111111-1111-1111-1111-111111111111", 0)]}


def main():
    cn = "loc-t07c-obs-http-%d" % int(time.time())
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
        record("migration 0001-0010 乾淨套用", True, "%d 檔" % len(files))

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
 ('{ASSET_A}','{INST}','{TA}','{SITE_A1}','AST-A','Asset A','equipment');
INSERT INTO devices (id, installation_id, tenant_id, site_id, device_code) VALUES
 ('{DEV_A}','{INST}','{TA}','{SITE_A1}','SN-A'),('{DEV_A_NB}','{INST}','{TA}','{SITE_A1}','SN-A-NB'),
 ('{DEV_A_S2}','{INST}','{TA}','{SITE_A2}','SN-A-S2'),('{DEV_B}','{INST}','{TB}','{SITE_B1}','SN-B');
INSERT INTO asset_device_bindings (id, installation_id, tenant_id, asset_id, device_id, binding_role, bound_by, bind_method, valid_from, verification) VALUES
 ('{BIND_A}','{INST}','{TA}','{ASSET_A}','{DEV_A}','primary_tag','{PA}','admin','2026-10-01T00:00:00+00','{{}}'::jsonb);
""")
        record("seed 兩租戶（device A 有綁定、A_NB 無綁定、B）", rc == 0,
               (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        dsn = "postgresql+psycopg2://%s:%s@127.0.0.1:%d/%s" % (PGUSER, PGPW, HOST_PORT, PGDB)
        common = dict(auth=AuthConfig(iss=ISS, aud=AUD, secret=SECRET, kid=KID),
                      clock=SystemClock(), secrets=SingleKeySecrets(SECRET, KID),
                      revocation=NoRevocation(), authz=StaticAuthz(AUTHZ))
        app = create_app(dsn=dsn, **common)
        ready = False
        from sqlalchemy import text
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
        AH = {"Authorization": "Bearer " + tok(issuer, PA, CTX_A, TA)}
        APINH = {"Authorization": "Bearer " + tok(issuer, PA, CTX_A_PIN, TA)}
        BH = {"Authorization": "Bearer " + tok(issuer, PB, CTX_B, TB)}

        def H(hdrs, idem=True):
            h = dict(hdrs)
            if idem:
                h["Idempotency-Key"] = str(_uuid.uuid4())
            return h

        def count(where):
            _, out, _ = run_as_api(cn, "SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s';" % (INST, TA),
                                   "SELECT count(*) FROM %s;" % where)
            return last(out)

        # ── ALLOW：兩筆有效觀測 → 202 accepted、落庫、asset_id 回填 ──────────
        BID1 = "c1000000-0000-0000-0000-0000000000b1"
        items2 = [obs("e1000000-0000-0000-0000-0000000000a1", 0),
                  obs("e1000000-0000-0000-0000-0000000000a2", 1, source="ble_rssi", rssi_dbm=-60, latitude=None, longitude=None)]
        r = client.post("/v1/observations:batch", headers=H(AH), json=batch(BID1, items=items2))
        j = r.json() if r.status_code == 202 else {}
        record("ALLOW 兩筆有效 → 202 accepted、accepted_count=2",
               r.status_code == 202 and j.get("status") == "accepted" and j.get("accepted_count") == 2 and j.get("rejected_count") == 0,
               "status=%s body=%s" % (r.status_code, str(j)[:120]))
        record("落庫：observation_batches 1 筆", count("observation_batches") == "1", "cnt=" + count("observation_batches"))
        record("落庫：observations 2 筆", count("observations") == "2", "cnt=" + count("observations"))
        _, aid, _ = run_as_api(cn, "SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s';" % (INST, TA),
                               "SELECT count(*) FROM observations WHERE asset_id='%s';" % ASSET_A)
        record("dependency：綁定解析回填 asset_id（2 筆皆 = ASSET_A）", last(aid) == "2", "asset filled=" + last(aid))
        # 分割路由：observed_at 2026-10 → observations_2026_10
        _, part, _ = run_as_api(cn, "SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s';" % (INST, TA),
                                "SELECT DISTINCT tableoid::regclass::text FROM observations;")
        record("分割路由：觀測落 observations_2026_10（tableoid 證）", last(part).endswith("observations_2026_10"), "part=" + last(part))

        # ── 冪等重放：同 body 重送 → 202、不重複寫 ──────────────────────────
        r = client.post("/v1/observations:batch", headers=H(AH), json=batch(BID1, items=items2))
        record("冪等重放：同 batch 同 body 重送 → 202 accepted", r.status_code == 202 and (r.json() or {}).get("status") == "accepted",
               "status=%s" % r.status_code)
        record("冪等重放：observations 仍 2 筆（不重複寫）", count("observations") == "2", "cnt=" + count("observations"))

        # ── 冪等衝突：同 batch_id 異 body → 409 ──────────────────────────────
        r = client.post("/v1/observations:batch", headers=H(AH),
                        json=batch(BID1, items=[obs("e1000000-0000-0000-0000-0000000000a9", 2)]))
        record("冪等衝突：同 batch_id 異 payload → 409 IDEMPOTENCY_PAYLOAD_MISMATCH（契約 Conflict 碼）",
               r.status_code == 409 and (r.json() or {}).get("code") == "IDEMPOTENCY_PAYLOAD_MISMATCH", "status=%s" % r.status_code)

        # ── 部分接受：1 有效 1 無效 → 202 partial、item_errors 為 Problem ────
        BID2 = "c1000000-0000-0000-0000-0000000000b2"
        # seq 2/3（避開 BID1 已用的 seq 0/1；同 device 同 observed_at 的 sequence_no 全域唯一）。
        itemsp = [obs("e2000000-0000-0000-0000-0000000000a1", 2),
                  obs("e2000000-0000-0000-0000-0000000000a2", 3, source="laser")]
        r = client.post("/v1/observations:batch", headers=H(AH), json=batch(BID2, items=itemsp))
        j = r.json() if r.status_code == 202 else {}
        ie = (j.get("item_errors") or [{}])[0]
        record("部分接受：1 有效 1 無效 → 202 partial、accepted=1/rejected=1",
               r.status_code == 202 and j.get("status") == "partial" and j.get("accepted_count") == 1 and j.get("rejected_count") == 1,
               "status=%s" % r.status_code)
        record("item_errors 為契約 Problem（type/title/status/code/trace_id）",
               set(ie.keys()) >= {"type", "title", "status", "code", "trace_id"}, "keys=%s" % sorted(ie.keys()))

        # ── 無綁定 device：asset_id NULL、仍 202 ──────────────────────────────
        BID3 = "c1000000-0000-0000-0000-0000000000b3"
        r = client.post("/v1/observations:batch", headers=H(AH),
                        json=batch(BID3, dev=DEV_A_NB, items=[obs("e3000000-0000-0000-0000-0000000000a1", 0)]))
        record("無綁定 device → 202 accepted、asset_id NULL（不拒批）",
               r.status_code == 202 and (r.json() or {}).get("status") == "accepted", "status=%s" % r.status_code)
        _, anull, _ = run_as_api(cn, "SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s';" % (INST, TA),
                                 "SELECT count(*) FROM observations WHERE device_id='%s' AND asset_id IS NULL;" % DEV_A_NB)
        record("無綁定 device 觀測 asset_id 為 NULL", last(anull) == "1", "nullcnt=" + last(anull))

        # ── DENY ────────────────────────────────────────────────────────────
        r = client.post("/v1/observations:batch", headers=H({}), json=batch("c1000000-0000-0000-0000-0000000000c1"))
        record("DENY 無 token → 401", r.status_code == 401, "status=%s" % r.status_code)
        r = client.post("/v1/observations:batch", headers=AH, json=batch("c1000000-0000-0000-0000-0000000000c2"))
        record("DENY 缺 Idempotency-Key → 400", r.status_code == 400 and (r.json() or {}).get("code") == "VALIDATION_FAILED", "status=%s" % r.status_code)
        r = client.post("/v1/observations:batch", headers={**AH, "Idempotency-Key": "not-a-uuid"}, json=batch("c1000000-0000-0000-0000-0000000000c3"))
        record("DENY Idempotency-Key 非 UUID → 400", r.status_code == 400, "status=%s" % r.status_code)
        r = client.post("/v1/observations:batch", headers=H(AH), json=batch("not-a-uuid"))
        record("DENY 封套非法（batch_id 非 UUID）→ 400", r.status_code == 400, "status=%s" % r.status_code)
        big = [obs("e4000000-0000-0000-0000-%012d" % i, i) for i in range(101)]
        r = client.post("/v1/observations:batch", headers=H(AH), json=batch("c1000000-0000-0000-0000-0000000000c4", items=big, end=200))
        record("DENY >100 筆 → 413", r.status_code == 413, "status=%s" % r.status_code)
        r = client.post("/v1/observations:batch", headers=H(BH), json=batch("c1000000-0000-0000-0000-0000000000c5", dev=DEV_A))
        record("DENY B 情境提交 A 的 device（跨租戶不在情境）→ 403", r.status_code == 403, "status=%s" % r.status_code)
        # site scope（M1 收斂）：pinned-A1 情境提交 A2 站 device → 403。
        r = client.post("/v1/observations:batch", headers=H(APINH),
                        json=batch("c1000000-0000-0000-0000-0000000000c6", dev=DEV_A_S2,
                                   items=[obs("e6000000-0000-0000-0000-0000000000a1", 0)]))
        record("DENY pinned-A1 情境提交 A2 站 device → 403（site scope 收斂）", r.status_code == 403, "status=%s" % r.status_code)
        # 全拒批次（全無效）→ 400、errors 為契約 {field,reason}。
        r = client.post("/v1/observations:batch", headers=H(AH),
                        json=batch("c1000000-0000-0000-0000-0000000000c7",
                                   items=[obs("e7000000-0000-0000-0000-0000000000a1", 4, source="laser"),
                                          obs("e7000000-0000-0000-0000-0000000000a2", 5, source="bogus")]))
        jr = r.json() if r.status_code == 400 else {}
        err0 = (jr.get("errors") or [{}])[0]
        record("DENY 全筆無效 → 400、不落庫", r.status_code == 400 and jr.get("code") == "VALIDATION_FAILED", "status=%s" % r.status_code)
        record("全拒 errors 為契約 {field,reason} 形狀", set(err0.keys()) == {"field", "reason"}, "keys=%s" % sorted(err0.keys()))
        # 重複序號（同 device 同 observed_at seq 0，BID1 已用）→ 400（observations 23505＝重複觀測，非冪等衝突）。
        r = client.post("/v1/observations:batch", headers=H(AH),
                        json=batch("c1000000-0000-0000-0000-0000000000c8",
                                   items=[obs("e8000000-0000-0000-0000-0000000000a1", 0)]))
        record("DENY 重複序號(device+observed_at+seq 已存在) → 400（非 409；observations 23505→VALIDATION_FAILED）",
               r.status_code == 400, "status=%s" % r.status_code)

        # ── RLS mutation（L）──────────────────────────────────────────────────
        BIDB = "c1000000-0000-0000-0000-0000000000bb"
        r = client.post("/v1/observations:batch", headers=H(BH),
                        json=batch(BIDB, dev=DEV_B, items=[obs("e5000000-0000-0000-0000-0000000000b1", 0)]))
        record("前置：B 情境提交自己的觀測 → 202", r.status_code == 202, "status=%s" % r.status_code)
        CTX_A_SQL = "SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s';" % (INST, TA)
        _, ca, _ = run_as_api(cn, CTX_A_SQL, "SELECT count(*) FROM observations WHERE tenant_id='%s';" % TB)
        record("RLS：A 情境看不到 B 的觀測（0）", last(ca) == "0", "A見B=" + last(ca))
        try:
            rc_dis, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                               "ALTER TABLE observations DISABLE ROW LEVEL SECURITY"])
            record("mutation 前置：關閉 observations RLS", rc_dis == 0)
            _, cap, _ = run_as_api(cn, CTX_A_SQL, "SELECT count(*) FROM observations WHERE tenant_id='%s';" % TB)
            record("MUTATION 關 RLS → A 情境穿透看見 B 的觀測（>=1）（證 RLS 承重）", last(cap) not in ("0", ""), "A見B=" + last(cap))
        finally:
            rc_en, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                              "ALTER TABLE observations ENABLE ROW LEVEL SECURITY"])
            rc_fc, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                              "ALTER TABLE observations FORCE ROW LEVEL SECURITY"])
            record("finally 復原 RLS（ENABLE+FORCE）", rc_en == 0 and rc_fc == 0)
        _, ca2, _ = run_as_api(cn, CTX_A_SQL, "SELECT count(*) FROM observations WHERE tenant_id='%s';" % TB)
        record("復原後 → A 又看不到 B 的觀測（0）（承重對照閉合）", last(ca2) == "0", "A見B=" + last(ca2))

        # ── M2（進件「整批 400」修補；本卡 PLATFORM-INGEST-PARTITION-FIX）──
        # 修前失敗型態：通過 domain 的筆在 adapter 落庫時被 DB 拒（跨月 23514／溢位 22003／壞格式 22P02）→整批 rollback→整批 400。
        # 修後：跨月→default 分割收下；數值溢位/壞 UUID→domain 逐筆 item_error（partial），有效筆仍落庫。
        BIDM1 = "c1000000-0000-0000-0000-0000000000d1"
        BIDM2 = "c1000000-0000-0000-0000-0000000000d2"
        BIDM3 = "c1000000-0000-0000-0000-0000000000d3"
        # (1) 跨月 observed_at（2026-12，無對應月分割）→ default 分割收下、整批仍 202（修前：23514 整批 400）
        r = client.post("/v1/observations:batch", headers=H(AH),
                        json=batch(BIDM1, dev=DEV_A_NB, start=0, end=5,
                                   items=[obs("ed000000-0000-0000-0000-0000000000a1", 0, at="2026-12-15T08:00:00+00:00")]))
        record("M2(1) 跨月 observed_at → 202（default 分割收下、非 23514 整批 400）",
               r.status_code == 202 and (r.json() or {}).get("status") == "accepted", "status=%s" % r.status_code)
        _, dpart, _ = run_as_api(cn, "SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s';" % (INST, TA),
                                 "SELECT tableoid::regclass::text FROM observations WHERE id='ed000000-0000-0000-0000-0000000000a1';")
        record("M2(1) 跨月觀測落 observations_default（tableoid 證）", last(dpart).endswith("observations_default"), "part=" + last(dpart))
        # (2) 單筆 altitude_m 溢位（numeric(9,2) 外）＋一筆有效 → 202 partial、溢位筆逐筆拒絕（修前：22003 整批 400）
        r = client.post("/v1/observations:batch", headers=H(AH),
                        json=batch(BIDM2, dev=DEV_A_NB, start=0, end=5,
                                   items=[obs("ed000000-0000-0000-0000-0000000000b1", 0, at="2026-10-16T08:00:00+00:00"),
                                          obs("ed000000-0000-0000-0000-0000000000b2", 1, at="2026-10-16T08:00:00+00:00", altitude_m=100000000.0)]))
        j = r.json() if r.status_code == 202 else {}
        record("M2(2) altitude_m 溢位 → 202 partial、溢位筆逐筆拒絕（修前 22003 整批 400）",
               r.status_code == 202 and j.get("status") == "partial" and j.get("accepted_count") == 1 and j.get("rejected_count") == 1,
               "status=%s body=%s" % (r.status_code, str(j)[:100]))
        # (3) 單筆 floor_id=urn:uuid（PG cast 不收）＋一筆有效 → 202 partial、該筆逐筆拒絕（修前：22P02 整批 400）
        r = client.post("/v1/observations:batch", headers=H(AH),
                        json=batch(BIDM3, dev=DEV_A_NB, start=0, end=5,
                                   items=[obs("ed000000-0000-0000-0000-0000000000c1", 0, at="2026-10-17T08:00:00+00:00"),
                                          obs("ed000000-0000-0000-0000-0000000000c2", 1, at="2026-10-17T08:00:00+00:00", floor_id="urn:uuid:aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")]))
        j = r.json() if r.status_code == 202 else {}
        record("M2(3) floor_id urn:uuid → 202 partial、該筆逐筆拒絕（修前 22P02 整批 400）",
               r.status_code == 202 and j.get("status") == "partial" and j.get("accepted_count") == 1 and j.get("rejected_count") == 1,
               "status=%s" % r.status_code)
        # (4) 非嚴格 RFC3339 的 observed_at（偏移帶秒 +00:00:00；fromisoformat 可能寬容、PG timestamptz 不收）
        #     ＋一筆有效 → 202 partial、該筆逐筆拒絕（Codex R1 Major：修前此類壞時間落 adapter→22007 整批 400）。
        BIDM4 = "c1000000-0000-0000-0000-0000000000d4"
        r = client.post("/v1/observations:batch", headers=H(AH),
                        json=batch(BIDM4, dev=DEV_A_NB, start=0, end=5,
                                   items=[obs("ed000000-0000-0000-0000-0000000000e1", 0, at="2026-10-18T08:00:00+00:00"),
                                          obs("ed000000-0000-0000-0000-0000000000e2", 1, at="2026-10-18T08:00:00+00:00:00")]))
        j = r.json() if r.status_code == 202 else {}
        record("M2(4) 非嚴格 RFC3339 時間 → 202 partial、該筆逐筆拒絕（修前 22007 整批 400；嚴格正則把關）",
               r.status_code == 202 and j.get("status") == "partial" and j.get("accepted_count") == 1 and j.get("rejected_count") == 1,
               "status=%s body=%s" % (r.status_code, str(j)[:100]))
        # (5) 時區偏移超 PG 上限（+16:00 > ±15:59 MAX_TZDISP；正則/fromisoformat 放行、PG 不收）＋一筆有效
        #     → 202 partial、該筆逐筆拒絕（Codex R2 Major：修前此偏移落 adapter→22007 整批 400）。
        BIDM5 = "c1000000-0000-0000-0000-0000000000d5"
        r = client.post("/v1/observations:batch", headers=H(AH),
                        json=batch(BIDM5, dev=DEV_A_NB, start=0, end=5,
                                   items=[obs("ed000000-0000-0000-0000-0000000000f1", 0, at="2026-10-19T08:00:00+00:00"),
                                          obs("ed000000-0000-0000-0000-0000000000f2", 1, at="2026-10-19T08:00:00+16:00")]))
        j = r.json() if r.status_code == 202 else {}
        record("M2(5) 時區偏移 +16:00 超 PG ±15:59 → 202 partial、該筆逐筆拒絕（修前 22007 整批 400；偏移幅度檢查）",
               r.status_code == 202 and j.get("status") == "partial" and j.get("accepted_count") == 1 and j.get("rejected_count") == 1,
               "status=%s body=%s" % (r.status_code, str(j)[:100]))
        # (6) 時區偏移分鐘非法 +14:60（Python 正規化為 15:00 放行、PG 拒分鐘≥60）＋一筆有效 → 202 partial、該筆逐筆拒絕
        #     （Codex R3 Major：正則收緊 MM 為 [0-5]\d 後逐筆拒、非整批 400）。
        BIDM6 = "c1000000-0000-0000-0000-0000000000d6"
        r = client.post("/v1/observations:batch", headers=H(AH),
                        json=batch(BIDM6, dev=DEV_A_NB, start=0, end=5,
                                   items=[obs("ed000000-0000-0000-0000-0000000000f3", 0, at="2026-10-20T08:00:00+00:00"),
                                          obs("ed000000-0000-0000-0000-0000000000f4", 1, at="2026-10-20T08:00:00+14:60")]))
        j = r.json() if r.status_code == 202 else {}
        record("M2(6) 時區偏移分鐘 +14:60 非法 → 202 partial、該筆逐筆拒絕（修前整批 400；正則 MM [0-5]\\d）",
               r.status_code == 202 and j.get("status") == "partial" and j.get("accepted_count") == 1 and j.get("rejected_count") == 1,
               "status=%s body=%s" % (r.status_code, str(j)[:100]))

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for x in results if x[1]), len(results))
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-T07C" / "commands" / "verify-ingestion-http-summary.txt"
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
