#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T08C /v1/positions/latest HTTP＋真機 adapter 整合承重（FastAPI TestClient + 真庫）。

延續 T07C verify_ingestion_http_db.py：固定 digest 容器、套 0001-0011、seed 兩租戶，TestClient 實跑
HTTP Bearer→auth→per-request SET LOCAL app.*→FORCE RLS→SqlPositionStore→契約回應（ObservationEstimate list）。

承重：
- ProfileProvider：讀 site active position_profile（有/無）。
- 落庫＋is_latest 單一交易切換（adapter 直呼模擬 worker）：persist asset A Oct(latest)→再 persist Nov→
  跨月全域單一 is_latest（舊 false、新 true），每 asset advisory lock 序列化。
- GET /v1/positions/latest?site_id=：200 {items,server_time}、PositionEstimate 契約欄位；include_simulated 過濾；
  updated_after 過濾；site_id 必填 UUID（缺/非法→400）；site 不在情境→403；無 token→401。
- RLS mutation（L）：關 position_estimates 父/子分割 RLS→A 穿透見 B→復原。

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
PLATFORM_ROOT = HERE.parents[2]
MIG_DIR = PLATFORM_ROOT / "infra" / "migrations"
sys.path.insert(0, str(PLATFORM_ROOT))
sys.path.insert(0, str(PLATFORM_ROOT / "apps" / "api-host" / "src"))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from api_host import db  # noqa: E402
from api_host.main import create_app  # noqa: E402
from api_host.security import AuthConfig, NoRevocation, StaticAuthz, SingleKeySecrets, SystemClock  # noqa: E402
from modules.identity.application import verify_access_token  # noqa: E402
from modules.identity.issuer import IssuerConfig, LocalTestIssuer  # noqa: E402
from modules.positioning.adapters.sql import SqlPositionStore  # noqa: E402
from modules.positioning.domain import PositionEstimate  # noqa: E402

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"
HOST_PORT = int(os.environ.get("LOC_DB_PORT", "55436"))

ISS = "https://local-test-issuer.location.test"
AUD = "location-api"
SECRET = b"t08c-local-test-issuer-hs256-secret-DO-NOT-USE-IN-PROD"
KID = "t08c-test-key-1"
AUTHZ = 7

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
PA = "a0000000-0000-0000-0000-0000000000a1"
PB = "b0000000-0000-0000-0000-0000000000b1"
SITE_A1 = "50000000-0000-0000-0000-0000000000a1"
SITE_B1 = "50000000-0000-0000-0000-0000000000b1"
ASSET_A = "a7000000-0000-0000-0000-0000000000a1"
ASSET_A2 = "a7000000-0000-0000-0000-0000000000a2"
ASSET_B = "a7000000-0000-0000-0000-0000000000b1"
PROF_A = "70000000-0000-0000-0000-0000000000a1"
PROF_B = "70000000-0000-0000-0000-0000000000b1"
CTX_A = "c0000000-0000-0000-0000-0000000a0001"
CTX_B = "c0000000-0000-0000-0000-0000000b0001"
OBS1 = "e9000000-0000-0000-0000-0000000000a1"
E1 = "11111111-0000-0000-0000-0000000000a1"
E2 = "11111111-0000-0000-0000-0000000000a2"
E3 = "11111111-0000-0000-0000-0000000000a3"
EB = "11111111-0000-0000-0000-0000000000b1"
OCT = "2026-10-15T08:00:00+00:00"
NOV = "2026-11-15T08:00:00+00:00"

results = []


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (" :: " + detail) if detail else ""), flush=True)


def sh(args, data=None, timeout=120):
    r = subprocess.run(args, input=data, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode, (r.stdout or ""), (r.stderr or "")


def psql_script(cn, body):
    return sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-v", "ON_ERROR_STOP=1", "-f", "-"], data=body)


def run_as_api(cn, set_local, tail):
    full = "SET ROLE app_api; BEGIN; %s %s COMMIT;" % (set_local, tail)
    return sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-q", "-v", "ON_ERROR_STOP=1", "-tAc", full])


def last(s):
    xs = [x for x in s.strip().splitlines() if x.strip() != ""]
    return xs[-1] if xs else ""


def wait_ready(cn, tries=60):
    for _ in range(tries):
        rc, out, _ = sh(["docker", "exec", cn, "psql", "postgresql://%s:%s@127.0.0.1:5432/%s" % (PGUSER, PGPW, PGDB), "-tAc", "SELECT 1"])
        if rc == 0 and out.strip() == "1":
            return True
        time.sleep(1)
    return False


def tok(issuer, sub, ctx, tenant):
    return issuer.mint_access_token(sub=sub, sid="s-" + ctx[-6:], jti="j-" + ctx[-6:], installation_id=INST,
                                    brand_id="brand-1", tenant_id=tenant, active_context_id=ctx,
                                    organization_id="org-1", membership_id="mem-" + sub[:6], authz_version=AUTHZ)


def est(eid, asset, at, *, source="gps", qs=85.0, qb="excellent", lat=25.0, lon=121.5, acc=5.0, sim=False):
    return PositionEstimate(id=eid, asset_id=asset, estimated_at=at, source_type=source,
                            quality_score=qs, quality_band=qb, simulated=sim,
                            explanation={"winner": OBS1, "subscores": {OBS1: qs}, "rejected": [], "stale": False},
                            source_observation_ids=[OBS1], profile_id=PROF_A, profile_version=1,
                            latitude=lat, longitude=lon, accuracy_m=acc)


def main():
    cn = "loc-t08c-pos-http-%d" % int(time.time())
    rc, _, err = sh(["docker", "run", "-d", "--name", cn, "-p", "%d:5432" % HOST_PORT,
                     "-e", "POSTGRES_USER=%s" % PGUSER, "-e", "POSTGRES_PASSWORD=%s" % PGPW,
                     "-e", "POSTGRES_DB=%s" % PGDB, IMAGE])
    if rc != 0:
        print("INFRA-FAIL 容器啟動: " + err.strip(), file=sys.stderr)
        return 2
    try:
        if not wait_ready(cn):
            print("INFRA-FAIL 容器未就緒", file=sys.stderr)
            return 2
        _, imgid, _ = sh(["docker", "inspect", "-f", "{{.Image}}", cn])
        _, rd, _ = sh(["docker", "image", "inspect", "-f", "{{json .RepoDigests}}", imgid.strip()])
        record("digest 綁定", PINNED_DIGEST in rd, rd.strip()[:60])

        files = sorted(MIG_DIR.glob("0*.sql"))
        for f in files:
            rc, _, e = psql_script(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                print("INFRA-FAIL migration %s: %s" % (f.name, e[-200:]), file=sys.stderr)
                return 2
        record("migration 0001-0011 乾淨套用", True, "%d 檔" % len(files))

        rc, _, e = psql_script(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES ('{TA}','{INST}','tA','A'),('{TB}','{INST}','tB','B');
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name) VALUES ('{PA}','{INST}','{TA}','sub-A','Alice'),('{PB}','{INST}','{TB}','sub-B','Bob');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES ('{SITE_A1}','{INST}','{TA}','sA1','SA1'),('{SITE_B1}','{INST}','{TB}','sB1','SB1');
INSERT INTO active_contexts (id, installation_id, tenant_id, principal_id, site_id) VALUES ('{CTX_A}','{INST}','{TA}','{PA}',NULL),('{CTX_B}','{INST}','{TB}','{PB}',NULL);
INSERT INTO assets (id, installation_id, tenant_id, site_id, asset_code, name, asset_type) VALUES
 ('{ASSET_A}','{INST}','{TA}','{SITE_A1}','A','A','equipment'),('{ASSET_A2}','{INST}','{TA}','{SITE_A1}','A2','A2','equipment'),
 ('{ASSET_B}','{INST}','{TB}','{SITE_B1}','B','B','equipment');
INSERT INTO position_profiles (id, installation_id, tenant_id, site_id, name, version, status, approved_by) VALUES
 ('{PROF_A}','{INST}','{TA}','{SITE_A1}','prof','1','active','{PA}'),
 ('{PROF_B}','{INST}','{TB}','{SITE_B1}','prof','1','active','{PB}');
""")
        record("seed 兩租戶 sites/assets/active profile", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        dsn = "postgresql+psycopg2://%s:%s@127.0.0.1:%d/%s" % (PGUSER, PGPW, HOST_PORT, PGDB)
        common = dict(auth=AuthConfig(iss=ISS, aud=AUD, secret=SECRET, kid=KID), clock=SystemClock(),
                      secrets=SingleKeySecrets(SECRET, KID), revocation=NoRevocation(), authz=StaticAuthz(AUTHZ))
        app = create_app(dsn=dsn, **common)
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

        issuer = LocalTestIssuer(IssuerConfig(iss=ISS, aud=AUD, secret=SECRET, kid=KID), now_epoch=SystemClock().now_epoch)
        client = TestClient(app, raise_server_exceptions=False)
        AH = {"Authorization": "Bearer " + tok(issuer, PA, CTX_A, TA)}
        BH = {"Authorization": "Bearer " + tok(issuer, PB, CTX_B, TB)}
        prinA = verify_access_token(tok(issuer, PA, CTX_A, TA), expected_iss=ISS, expected_aud=AUD,
                                    secrets=SingleKeySecrets(SECRET, KID), clock=SystemClock(),
                                    revocation=NoRevocation(), authz=StaticAuthz(AUTHZ))
        prinB = verify_access_token(tok(issuer, PB, CTX_B, TB), expected_iss=ISS, expected_aud=AUD,
                                    secrets=SingleKeySecrets(SECRET, KID), clock=SystemClock(),
                                    revocation=NoRevocation(), authz=StaticAuthz(AUTHZ))

        def persist(principal, e):
            with db.request_context(app.state.engine, principal) as conn:
                return SqlPositionStore(conn).persist_estimate_and_promote(e)

        def cnt(where, tenant=TA):
            ctx = "SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s';" % (INST, tenant)
            _, out, _ = run_as_api(cn, ctx, "SELECT count(*) FROM position_estimates WHERE %s;" % where)
            return last(out)

        # ── ProfileProvider ──
        with db.request_context(app.state.engine, prinA) as conn:
            prof = SqlPositionStore(conn).active_profile(SITE_A1)
            none_prof = SqlPositionStore(conn).active_profile("50000000-0000-0000-0000-0000000000ff")
        record("dependency：active_profile 讀到 A 的 active profile（id/version）", prof is not None and prof.get("id") == PROF_A and prof.get("version") == 1, str(prof)[:80])
        record("dependency：無 active profile 的 site → None", none_prof is None)

        # ── 落庫＋is_latest（adapter 直呼模擬 worker）──
        persist(prinA, est(E1, ASSET_A, OCT))
        record("ALLOW persist estimate(A, Oct) → 落庫", cnt("id='%s'" % E1) == "1", "cnt=" + cnt("id='%s'" % E1))
        record("persist 後 is_latest=true", cnt("id='%s' AND is_latest" % E1) == "1")

        # ── GET /v1/positions/latest ──
        r = client.get("/v1/positions/latest", params={"site_id": SITE_A1}, headers=AH)
        j = r.json() if r.status_code == 200 else {}
        it = (j.get("items") or [])
        shape = set(it[0].keys()) >= {"id", "asset_id", "estimated_at", "source_type", "quality_score", "quality_band", "simulated", "explanation"} if it else False
        record("ALLOW GET latest(site A1) → 200、items 含 asset A、PositionEstimate 欄位齊",
               r.status_code == 200 and len(it) == 1 and it[0].get("asset_id") == ASSET_A and shape, "status=%s n=%d" % (r.status_code, len(it)))
        record("GET 回 server_time", bool(j.get("server_time")))

        # ── is_latest 單一交易切換（跨月）──
        persist(prinA, est(E2, ASSET_A, NOV, qb="good", qs=72.0))
        record("切換後：asset A 僅一筆 is_latest（跨月全域唯一）", cnt("asset_id='%s' AND is_latest" % ASSET_A) == "1", "latest=" + cnt("asset_id='%s' AND is_latest" % ASSET_A))
        record("切換後：舊 E1 is_latest=false", cnt("id='%s' AND is_latest" % E1) == "0")
        record("切換後：新 E2 is_latest=true", cnt("id='%s' AND is_latest" % E2) == "1")
        r = client.get("/v1/positions/latest", params={"site_id": SITE_A1}, headers=AH)
        it = (r.json().get("items") or [])
        record("GET latest 回最新 E2（asset A 一筆、estimated_at=Nov）", len(it) == 1 and it[0].get("id") == E2, "n=%d" % len(it))

        # ── include_simulated ──
        persist(prinA, est(E3, ASSET_A2, OCT, sim=True))
        r = client.get("/v1/positions/latest", params={"site_id": SITE_A1}, headers=AH)
        ids = {x.get("id") for x in (r.json().get("items") or [])}
        record("include_simulated 預設 false：模擬估算 E3 被排除", E3 not in ids and E2 in ids, "ids=%s" % ids)
        r = client.get("/v1/positions/latest", params={"site_id": SITE_A1, "include_simulated": "true"}, headers=AH)
        ids = {x.get("id") for x in (r.json().get("items") or [])}
        record("include_simulated=true：模擬估算 E3 納入", E3 in ids)

        # ── updated_after ──
        r = client.get("/v1/positions/latest", params={"site_id": SITE_A1, "updated_after": "2027-01-01T00:00:00+00:00"}, headers=AH)
        record("updated_after 未來 → 0 items", r.status_code == 200 and len(r.json().get("items") or []) == 0, "n=%d" % len(r.json().get("items") or []))

        # ── IntegrityError 映射承重（Codex R1 M2）──
        # (a) DB 兜底：raw 以 app_api 插入同 asset 同月第二筆 is_latest=true → 子分割部分唯一 23505。
        dup = ("INSERT INTO position_estimates (installation_id,tenant_id,site_id,asset_id,estimated_at,"
               "source_type,source_observation_ids,profile_id,profile_version,quality_score,quality_band,"
               "latitude,longitude,accuracy_m,is_latest) VALUES (app.current_installation(),app.current_tenant(),"
               "'%s','%s','2026-10-20T00:00:00+00','gps',ARRAY['%s']::uuid[],'%s',1,80,'good',25,121,5,true);"
               % (SITE_A1, ASSET_A, OBS1, PROF_A))
        # ASSET_A 於 Oct 已有 E1(現 is_latest=false 已被切換)；為製造同月兩 true，先直接塞一筆 true 再塞第二筆 true。
        do = ("DO $$ BEGIN %s %s RAISE EXCEPTION 'NO_ERROR'; EXCEPTION WHEN OTHERS THEN RAISE NOTICE 'GOTSQLSTATE=%%', SQLSTATE; END $$;" % (dup, dup))
        _, _, err = run_as_api(cn, "SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s';" % (INST, TA), do)
        record("DB 兜底：同 asset 同月第二筆 is_latest=true → 23505（子分割部分唯一承重）", "GOTSQLSTATE=23505" in err, (err.strip().splitlines() or [""])[-1][-70:])
        # (b) adapter 映射：persist 指不存在 profile_id → 複合 FK 23503 → ValidationError。
        from modules.positioning.domain import ValidationError as _VE
        bad = est("11111111-0000-0000-0000-0000000000f9", ASSET_A, OCT)
        bad = PositionEstimate(id=bad.id, asset_id=bad.asset_id, estimated_at=bad.estimated_at, source_type=bad.source_type,
                               quality_score=bad.quality_score, quality_band=bad.quality_band, simulated=bad.simulated,
                               explanation=bad.explanation, source_observation_ids=bad.source_observation_ids,
                               profile_id="70000000-0000-0000-0000-0000000000ff", profile_version=1,
                               latitude=bad.latitude, longitude=bad.longitude, accuracy_m=bad.accuracy_m)
        mapped_ok = False
        try:
            persist(prinA, bad)
        except _VE:
            mapped_ok = True
        except Exception:
            mapped_ok = False
        record("adapter 映射：persist 指不存在 profile → 複合 FK 23503 → ValidationError", mapped_ok)

        # ── DENY ──
        r = client.get("/v1/positions/latest", params={"site_id": SITE_A1})
        record("DENY 無 token → 401", r.status_code == 401, "status=%s" % r.status_code)
        r = client.get("/v1/positions/latest", params={"site_id": SITE_A1, "updated_after": ""}, headers=AH)
        record("DENY 空 updated_after= → 400（提供但非法，不靜默略過）", r.status_code == 400, "status=%s" % r.status_code)
        r = client.get("/v1/positions/latest", params={"site_id": SITE_A1, "include_simulated": ""}, headers=AH)
        record("DENY 空 include_simulated= → 400（提供但非 bool）", r.status_code == 400, "status=%s" % r.status_code)
        r = client.get("/v1/positions/latest", headers=AH)
        record("DENY 缺 site_id → 400（契約必填）", r.status_code == 400 and (r.json() or {}).get("code") == "VALIDATION_FAILED", "status=%s" % r.status_code)
        r = client.get("/v1/positions/latest", params={"site_id": "nope"}, headers=AH)
        record("DENY site_id 非 UUID → 400", r.status_code == 400, "status=%s" % r.status_code)
        r = client.get("/v1/positions/latest", params={"site_id": SITE_A1, "updated_after": "2026-10-15"}, headers=AH)
        record("DENY updated_after 非 tz-aware → 400", r.status_code == 400, "status=%s" % r.status_code)
        r = client.get("/v1/positions/latest", params={"site_id": SITE_B1}, headers=AH)
        record("DENY A 查 B 的 site → 403 TENANT_SCOPE_DENIED", r.status_code == 403 and (r.json() or {}).get("code") == "TENANT_SCOPE_DENIED", "status=%s" % r.status_code)
        r = client.get("/v1/positions/latest", params={"site_id": SITE_A1}, headers=BH)
        record("DENY B 查 A 的 site → 403", r.status_code == 403, "status=%s" % r.status_code)

        # ── RLS mutation（L；父/子分割）──
        persist(prinB, PositionEstimate(id=EB, asset_id=ASSET_B, estimated_at=OCT, source_type="gps", quality_score=80.0,
                                        quality_band="good", simulated=False, explanation={"winner": OBS1},
                                        source_observation_ids=[OBS1], profile_id=PROF_B, profile_version=1,
                                        latitude=10.0, longitude=20.0, accuracy_m=5.0))
        record("前置：B 落庫自己的估算", cnt("id='%s'" % EB, tenant=TB) == "1", "B=" + cnt("id='%s'" % EB, tenant=TB))
        CTX_A_SQL = "SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s';" % (INST, TA)
        _, ca, _ = run_as_api(cn, CTX_A_SQL, "SELECT count(*) FROM position_estimates WHERE tenant_id='%s';" % TB)
        record("RLS：A 看不到 B 的估算（0）", last(ca) == "0", "A見B=" + last(ca))
        # app_api 預設僅父表權；授子分割 SELECT 以代表未來 worker 直查情境（證子分割 FORCE RLS 承重；比照 T08A）。
        sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc", "GRANT SELECT ON position_estimates_2026_10 TO app_api"])
        for tbl in ("position_estimates", "position_estimates_2026_10"):
            try:
                rc_d, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc", "ALTER TABLE %s DISABLE ROW LEVEL SECURITY" % tbl])
                record("mutation 前置：關 %s RLS" % tbl, rc_d == 0)
                _, ap, _ = run_as_api(cn, CTX_A_SQL, "SELECT count(*) FROM %s WHERE tenant_id='%s';" % (tbl, TB))
                record("MUTATION 關 %s RLS → A 穿透見 B（>=1）" % tbl, last(ap) not in ("0", ""), "A見B=" + last(ap))
            finally:
                sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc", "ALTER TABLE %s ENABLE ROW LEVEL SECURITY" % tbl])
                rc_f, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc", "ALTER TABLE %s FORCE ROW LEVEL SECURITY" % tbl])
                record("finally 復原 %s RLS（FORCE）" % tbl, rc_f == 0)
        _, ca2, _ = run_as_api(cn, CTX_A_SQL, "SELECT count(*) FROM position_estimates WHERE tenant_id='%s';" % TB)
        record("復原後 → A 又看不到 B（0）（父/子承重閉合）", last(ca2) == "0", "A見B=" + last(ca2))

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "") for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for x in results if x[1]), len(results))
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-T08C" / "commands" / "verify-positioning-http-summary.txt"
        try:
            out_f.parent.mkdir(parents=True, exist_ok=True)
            out_f.write_text(summary + "\n產生時間(本機)：" + time.strftime("%Y-%m-%dT%H:%M:%S%z"), encoding="utf-8")
        except Exception as ex:  # noqa: BLE001
            print("WARN summary: %s" % ex, file=sys.stderr)
            ok = False
        print("\n" + summary, flush=True)
        return 0 if ok else 1
    finally:
        sh(["docker", "rm", "-f", cn])


if __name__ == "__main__":
    sys.exit(main())
