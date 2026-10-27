#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T08A position_profiles／position_estimates（月分割）schema/RLS/複合 FK/約束/分割 真庫承重（SQL 級）。

延續 T07A verify_observations_db.py 模式：固定 digest 容器、套 0001-0011、app_api 情境、直接斷言 SQLSTATE。
承重：
  position_profiles（§5.3）：version>=1、status 列舉、unique(site,version)、每 site 單一 active（部分唯一 23505）、
    active 需 approved_by（CHECK 23514）、effective window、複合 FK (tenant,site) 23503。
  position_estimates（§5.4，分割）：quality_score[0,100]、quality_band 列舉、source_observation_ids 非空、
    lat/long 成對、複合 FK (tenant,site)/(tenant,asset)/(tenant,profile) 23503、每 asset 單一 is_latest（同月分割部分唯一 23505）、
    estimated_at 月分割路由（Oct→_2026_10、Nov→_2026_11）。
  共通：RLS 隔離（A 看不到 B）、不採信 body（WITH CHECK）、無情境 fail-closed、mutation（關 RLS→穿透→復原又擋）。

LOC_MIG_EXCLUDE=0011_position_profiles_estimates.sql 可產生「置入前」可重現 red。
退出碼：全 PASS=0；任一 FAIL 或基礎設施問題=非零。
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

from scripts.evidence_output import EvidencePublishError, publish_evidence_text  # noqa: E402

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
SITE_A1 = "50000000-0000-0000-0000-0000000000a1"
SITE_B1 = "50000000-0000-0000-0000-0000000000b1"
ASSET_A = "a7000000-0000-0000-0000-0000000000a1"
ASSET_B = "a7000000-0000-0000-0000-0000000000b1"
PROF_A = "70000000-0000-0000-0000-0000000000a1"
PROF_B = "70000000-0000-0000-0000-0000000000b1"
APPR = "a0000000-0000-0000-0000-0000000000a1"
EST_A = "e9000000-0000-0000-0000-0000000000a1"

CTX_A = "SET LOCAL app.installation_id = '%s'; SET LOCAL app.tenant_id = '%s';" % (INST, TA)
CTX_B = "SET LOCAL app.installation_id = '%s'; SET LOCAL app.tenant_id = '%s';" % (INST, TB)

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


def ins_profile(pid, site_id, *, version=1, status="draft", approved="NULL", tenant_literal=None):
    te = "'%s'" % tenant_literal if tenant_literal else "app.current_tenant()"
    appr = "NULL" if approved == "NULL" else "'%s'" % approved
    return ("INSERT INTO position_profiles "
            "(id, installation_id, tenant_id, site_id, name, version, status, approved_by) "
            "VALUES ('%s', app.current_installation(), %s, '%s', 'prof', %d, '%s', %s);"
            % (pid, te, site_id, version, status, appr))


def ins_est(eid, site_id, asset_id, profile_id, *, estimated="2026-10-15 00:00:00+00", source="gps",
            srcobs="ARRAY['%s'::uuid]" % EST_A, qscore="80.0", qband="good", lat="25.0", lon="121.5",
            is_latest="false", simulated="false", tenant_literal=None):
    te = "'%s'" % tenant_literal if tenant_literal else "app.current_tenant()"
    latv = "NULL" if lat == "NULL" else lat
    lonv = "NULL" if lon == "NULL" else lon
    return ("INSERT INTO position_estimates "
            "(id, installation_id, tenant_id, site_id, asset_id, estimated_at, source_type, source_observation_ids, "
            " profile_id, profile_version, latitude, longitude, quality_score, quality_band, simulated, is_latest) "
            "VALUES ('%s', app.current_installation(), %s, '%s', '%s', '%s', '%s', %s, '%s', 1, %s, %s, %s, '%s', %s, %s);"
            % (eid, te, site_id, asset_id, estimated, source, srcobs, profile_id, latv, lonv, qscore, qband, simulated, is_latest))


def deny(cn, ctx, tail, expect, name):
    do = ("DO $$ BEGIN %s RAISE EXCEPTION 'NO_ERROR'; "
          "EXCEPTION WHEN OTHERS THEN RAISE NOTICE 'GOTSQLSTATE=%%', SQLSTATE; END $$;" % tail)
    _, _, err = run_as_api(cn, ctx, do)
    record(name, ("GOTSQLSTATE=" + expect) in err, (err.strip().splitlines() or [""])[-1][-90:])


def main():
    external = os.environ.get("LOC_DB_CONTAINER")
    own = external is None
    cn = external or ("loc-t08a-pos-db-%d" % int(time.time()))
    if own:
        rc, _, err = sh(["docker", "run", "-d", "--name", cn,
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

        excl = set(x.strip() for x in os.environ.get("LOC_MIG_EXCLUDE", "").split(",") if x.strip())
        files = [f for f in sorted(MIG_DIR.glob("0*.sql")) if f.name not in excl]
        for f in files:
            rc, _, e = psql_script(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                record("migration 套用 " + f.name, False, (e.strip().splitlines() or ["rc=%d" % rc])[-1])
                return 1
        record("migration 0001-0011 乾淨套用", True, "%d 檔" % len(files))

        rc, _, e = psql_script(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES
 ('{TA}','{INST}','tenantA','A'),('{TB}','{INST}','tenantB','B');
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name) VALUES
 ('{APPR}','{INST}','{TA}','sub-A','Approver');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A1}','{INST}','{TA}','siteA1','Site A1'),('{SITE_B1}','{INST}','{TB}','siteB1','Site B1');
INSERT INTO assets (id, installation_id, tenant_id, site_id, asset_code, name, asset_type) VALUES
 ('{ASSET_A}','{INST}','{TA}','{SITE_A1}','AST-A','Asset A','equipment'),
 ('{ASSET_B}','{INST}','{TB}','{SITE_B1}','AST-B','Asset B','equipment');
""")
        record("seed 兩租戶 sites/assets/approver", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        # ── position_profiles ALLOW/DENY ──
        rc, _, e = run_as_api(cn, CTX_A, ins_profile(PROF_A, SITE_A1, version=1, status="active", approved=APPR))
        record("ALLOW A 建 active profile（有 approved_by）→ 成功", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")
        deny(cn, CTX_A, ins_profile("70000000-0000-0000-0000-0000000000c1", SITE_A1, version=1), "23505",
             "DENY profile unique(site,version) 重複 → 23505")
        deny(cn, CTX_A, ins_profile("70000000-0000-0000-0000-0000000000c2", SITE_A1, version=2, status="active", approved=APPR), "23505",
             "DENY 每 site 第二個 active → 部分唯一 23505")
        deny(cn, CTX_A, ins_profile("70000000-0000-0000-0000-0000000000c3", SITE_A1, version=3, status="active"), "23514",
             "DENY active 無 approved_by → CHECK 23514")
        deny(cn, CTX_A, ins_profile("70000000-0000-0000-0000-0000000000c4", SITE_A1, version=4, status="bogus"), "23514",
             "DENY profile status 非列舉 → 23514")
        deny(cn, CTX_A, ins_profile("70000000-0000-0000-0000-0000000000c5", SITE_B1, version=1), "23503",
             "DENY A 的 profile 指 B 的 site → 複合 FK 23503")

        # ── position_estimates ALLOW ──
        rc, _, e = run_as_api(cn, CTX_A, ins_est(EST_A, SITE_A1, ASSET_A, PROF_A, estimated="2026-10-15 00:00:00+00", is_latest="true"))
        record("ALLOW A 建 position_estimate（Oct, is_latest）→ 成功", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")
        rc, _, e = run_as_api(cn, CTX_A, ins_est("e9000000-0000-0000-0000-0000000000a2", SITE_A1, ASSET_A, PROF_A, estimated="2026-11-15 00:00:00+00"))
        record("ALLOW A 建 position_estimate（Nov, 非 latest）→ 成功", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")
        rc, _, e = run_as_api(cn, CTX_A, ins_est("e9000000-0000-0000-0000-0000000000a3", SITE_A1, ASSET_A, PROF_A, estimated="2026-11-16 00:00:00+00", simulated="true"))
        record("ALLOW A 建 simulated position_estimate（契約 simulated 欄位）→ 成功", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")
        _, sc, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM position_estimates WHERE simulated = true;")
        record("simulated 欄位可查（include_simulated 過濾地基）", last(sc) == "1", "sim=" + last(sc))

        # 分割路由。
        _, o10, _ = run_as_api(cn, CTX_A, "SELECT tableoid::regclass::text FROM position_estimates WHERE estimated_at='2026-10-15 00:00:00+00';")
        record("分割路由 Oct estimate 落 position_estimates_2026_10", last(o10).endswith("position_estimates_2026_10"), "tbl=" + last(o10))
        _, o11, _ = run_as_api(cn, CTX_A, "SELECT tableoid::regclass::text FROM position_estimates WHERE estimated_at='2026-11-15 00:00:00+00';")
        record("分割路由 Nov estimate 落 position_estimates_2026_11", last(o11).endswith("position_estimates_2026_11"), "tbl=" + last(o11))

        # ── position_estimates DENY ──
        deny(cn, CTX_A, ins_est("e9000000-0000-0000-0000-0000000000c1", SITE_A1, ASSET_A, PROF_A, qscore="101"), "23514",
             "DENY estimate quality_score>100 → 23514")
        deny(cn, CTX_A, ins_est("e9000000-0000-0000-0000-0000000000c2", SITE_A1, ASSET_A, PROF_A, qband="bogus"), "23514",
             "DENY estimate quality_band 非列舉 → 23514")
        deny(cn, CTX_A, ins_est("e9000000-0000-0000-0000-0000000000c3", SITE_A1, ASSET_A, PROF_A, srcobs="ARRAY[]::uuid[]"), "23514",
             "DENY estimate source_observation_ids 空 → 23514")
        deny(cn, CTX_A, ins_est("e9000000-0000-0000-0000-0000000000c4", SITE_A1, ASSET_A, PROF_A, lat="25.0", lon="NULL"), "23514",
             "DENY estimate lat 有 long 無（成對）→ 23514")
        deny(cn, CTX_A, ins_est("e9000000-0000-0000-0000-0000000000c5", SITE_A1, ASSET_A, PROF_A, lat="999", lon="100"), "23514",
             "DENY estimate latitude 超範圍 → 23514")
        deny(cn, CTX_A, ins_est("e9000000-0000-0000-0000-0000000000c6", SITE_B1, ASSET_A, PROF_A), "23503",
             "DENY A 的 estimate 指 B 的 site → 複合 FK 23503")
        deny(cn, CTX_A, ins_est("e9000000-0000-0000-0000-0000000000c7", SITE_A1, ASSET_B, PROF_A), "23503",
             "DENY A 的 estimate 指 B 的 asset → 複合 FK 23503")
        deny(cn, CTX_A, ins_est("e9000000-0000-0000-0000-0000000000c8", SITE_A1, ASSET_A, "70000000-0000-0000-0000-0000000000f9"), "23503",
             "DENY estimate profile_id 不存在 → 複合 FK 23503")
        deny(cn, CTX_A, ins_est("e9000000-0000-0000-0000-0000000000c9", SITE_A1, ASSET_A, PROF_A, estimated="2026-10-20 00:00:00+00", is_latest="true"), "23505",
             "DENY 同 asset 同月第二筆 is_latest → 部分唯一 23505")

        # 不採信 body：A 情境把 estimate.tenant 寫成 B（FK 成立需 B 的 site/asset/profile；此處用 B site→會先撞 FK，改測 WITH CHECK 以 tenant_literal=B + A 自己資源）。
        rc, _, err = run_as_api(cn, CTX_A, ins_est("e9000000-0000-0000-0000-0000000000d1", SITE_A1, ASSET_A, PROF_A, tenant_literal=TB))
        record("DENY A 情境把 estimate.tenant 寫成 B → RLS WITH CHECK 擋（不採信 body）",
               rc != 0 and "row-level security" in err, "rc=%d" % rc)
        rc, _, _ = run_as_api(cn, "", ins_profile("70000000-0000-0000-0000-0000000000d2", SITE_A1, version=9))
        record("DENY 無情境建 profile → fail-closed", rc != 0, "rc=%d" % rc)

        # ── ISOLATION ──
        run_as_api(cn, CTX_B, ins_profile(PROF_B, SITE_B1, version=1, status="active", approved=APPR))
        run_as_api(cn, CTX_B, ins_est("e9000000-0000-0000-0000-0000000000b1", SITE_B1, ASSET_B, PROF_B, estimated="2026-10-16 00:00:00+00"))
        _, ca, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM position_estimates;")
        record("ISOLATION A 只見自己 estimates（3）", last(ca) == "3", "A=" + last(ca))
        _, cbo, _ = run_as_api(cn, CTX_B, "SELECT count(*) FROM position_estimates WHERE tenant_id='%s';" % TA)
        record("ISOLATION B 看不到 A 的 estimates（0）", last(cbo) == "0", "B見A=" + last(cbo))

        # ── MUTATION ──
        _, abv, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM position_estimates WHERE tenant_id='%s';" % TB)
        record("RLS：A 看不到 B 的 estimates（0）", last(abv) == "0", "A見B=" + last(abv))
        try:
            rc_d, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                             "ALTER TABLE position_estimates DISABLE ROW LEVEL SECURITY"])
            record("mutation 前置：關 position_estimates RLS", rc_d == 0)
            _, ap, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM position_estimates WHERE tenant_id='%s';" % TB)
            record("MUTATION 關 RLS → A 穿透見 B 的 estimates（>=1）", last(ap) not in ("0", ""), "A見B=" + last(ap))
        finally:
            sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                "ALTER TABLE position_estimates ENABLE ROW LEVEL SECURITY"])
            rc_f, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                             "ALTER TABLE position_estimates FORCE ROW LEVEL SECURITY"])
            record("finally 復原 position_estimates RLS（FORCE）", rc_f == 0)
        _, ap2, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM position_estimates WHERE tenant_id='%s';" % TB)
        record("復原後 → A 又看不到 B（0）（承重閉合）", last(ap2) == "0", "A見B=" + last(ap2))

        # 子分割 RLS mutation（驗收 #6 父/子皆承重）：子分割 FORCE RLS＝對「具子分割存取權之角色」的縱深防禦
        # （app_api 預設僅父表權、無法繞父表直查子分割）。此處由 superuser 授 app_api 子分割 SELECT 以代表
        # 未來 worker 直查情境，證明即使具子分割存取權，FORCE RLS 仍擋跨租戶；關閉即穿透、復原又擋（成對）。
        sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
            "GRANT SELECT ON position_estimates_2026_10 TO app_api"])
        _, cbase, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM position_estimates_2026_10 WHERE tenant_id='%s';" % TB)
        record("RLS（子分割）：A 直查 _2026_10 看不到 B（0）", last(cbase) == "0", "A見B=" + last(cbase))
        try:
            rc_cd, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                              "ALTER TABLE position_estimates_2026_10 DISABLE ROW LEVEL SECURITY"])
            record("mutation 前置：關 position_estimates_2026_10 子分割 RLS", rc_cd == 0)
            _, cpen, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM position_estimates_2026_10 WHERE tenant_id='%s';" % TB)
            record("MUTATION 關子分割 RLS → A 直查 _2026_10 穿透見 B（>=1）（證子分割 RLS 承重）", last(cpen) not in ("0", ""), "A見B=" + last(cpen))
        finally:
            sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                "ALTER TABLE position_estimates_2026_10 ENABLE ROW LEVEL SECURITY"])
            rc_cf, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                              "ALTER TABLE position_estimates_2026_10 FORCE ROW LEVEL SECURITY"])
            record("finally 復原子分割 RLS（FORCE）", rc_cf == 0)
        _, cpen2, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM position_estimates_2026_10 WHERE tenant_id='%s';" % TB)
        record("復原後 → A 直查 _2026_10 又看不到 B（0）（子分割承重閉合）", last(cpen2) == "0", "A見B=" + last(cpen2))

        # 分割 pruning + detach。
        _, plan, _ = psql_script(cn, "EXPLAIN SELECT * FROM position_estimates WHERE estimated_at = '2026-10-15 00:00:00+00';")
        record("分割 pruning：Oct 查詢計畫含 _2026_10、不含 _2026_11",
               ("position_estimates_2026_10" in plan) and ("position_estimates_2026_11" not in plan), plan.replace("\n", " ")[:90])
        rc, _, e = psql_script(cn, "ALTER TABLE position_estimates DETACH PARTITION position_estimates_2026_11; DROP TABLE position_estimates_2026_11;")
        record("分割 detach+retention drop 可重播（rc0；父表仍在）", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")
        _, parent_ok, _ = psql_script(cn, "SELECT to_regclass('public.position_estimates') IS NOT NULL;")
        record("detach 後父表 position_estimates 仍存在", "t" in parent_ok.lower(), parent_ok.strip()[:20])

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for r in results if r[1]), len(results))
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-T08A" / "commands" / "verify-positioning-db-summary.txt"
        try:
            publish_evidence_text(
                out_f,
                summary + "\n產生時間(本機)：" + time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                evidence_root=PLATFORM_ROOT / "qf" / "evidence",
            )
        except EvidencePublishError as ex:
            print("WARN summary: %s" % ex, file=sys.stderr)
            ok = False
        print("\n" + summary, flush=True)
        return 0 if ok else 1
    finally:
        if own:
            sh(["docker", "rm", "-f", cn])


if __name__ == "__main__":
    sys.exit(main())
