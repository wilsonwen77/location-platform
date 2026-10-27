#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-BATCH 卡A 幾何 schema 真庫承重（migration 0013：floors/zones/sites.boundary＋複合 FK）。

固定 digest postgis 容器、套 0001-0013、seed 兩租戶；以 app_api 情境（SET LOCAL app.*＋FORCE RLS）驗
allow/deny/dependency/mutation。退出碼：全 PASS=0；FAIL 或基礎設施問題=非零（fail-closed）。
真 red：LOC_MIG_EXCLUDE=0013_floors_zones_boundary.sql → floors/zones 不存在、exit1。
"""
import os
import subprocess
import sys
import time
from pathlib import Path

for _s in ("stdout", "stderr"):
    try:
        getattr(sys, _s).reconfigure(encoding="utf-8", errors="replace")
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
HOST_PORT = int(os.environ.get("LOC_DB_PORT", "55437"))

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
SA1 = "50000000-0000-0000-0000-0000000000a1"
SA2 = "50000000-0000-0000-0000-0000000000a2"
SB1 = "50000000-0000-0000-0000-0000000000b1"
FA1 = "f0000000-0000-0000-0000-0000000000a1"  # floor, tenant A site A1
ZA1 = "20000000-0000-0000-0000-0000000000a1"  # zone,  tenant A site A1 floor FA1
ASSET_A = "a7000000-0000-0000-0000-0000000000a1"

results = []


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (" :: " + detail) if detail else ""), flush=True)


def sh(args, data=None, timeout=120):
    r = subprocess.run(args, input=data, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode, (r.stdout or ""), (r.stderr or "")


def psql(cn, body):
    return sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-v", "ON_ERROR_STOP=1", "-f", "-"], data=body)


CTX_A = "SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s';" % (INST, TA)


def run_as_api(cn, ctx, tail):
    full = "SET ROLE app_api; BEGIN; %s %s COMMIT;" % (ctx, tail)
    return sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-q", "-v", "ON_ERROR_STOP=1", "-tAc", full])


def last(s):
    xs = [x for x in s.strip().splitlines() if x.strip() != ""]
    return xs[-1] if xs else ""


def deny(cn, ctx, tail, expect, name):
    # 以 app_api 情境在 DO 塊內跑違規 SQL，攔 SQLSTATE 比對。
    do = ("SET ROLE app_api; BEGIN; %s DO $$ BEGIN %s RAISE EXCEPTION 'NO_ERROR'; "
          "EXCEPTION WHEN OTHERS THEN RAISE NOTICE 'GOT=%%', SQLSTATE; END $$; ROLLBACK;" % (ctx, tail))
    _, _, err = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-q", "-tAc", do])
    ok = ("GOT=" + expect) in err
    record(name, ok, (err.strip().splitlines() or [""])[-1][-60:])


def wait_ready(cn, tries=60):
    for _ in range(tries):
        rc, out, _ = sh(["docker", "exec", cn, "psql", "postgresql://%s:%s@127.0.0.1:5432/%s" % (PGUSER, PGPW, PGDB), "-tAc", "SELECT 1"])
        if rc == 0 and out.strip() == "1":
            return True
        time.sleep(1)
    return False


def main():
    cn = "loc-geom-db-%d" % int(time.time())
    rc, _, err = sh(["docker", "run", "-d", "--name", cn, "-p", "%d:5432" % HOST_PORT,
                     "-e", "POSTGRES_USER=%s" % PGUSER, "-e", "POSTGRES_PASSWORD=%s" % PGPW,
                     "-e", "POSTGRES_DB=%s" % PGDB, IMAGE])
    if rc != 0:
        print("INFRA-FAIL 容器: " + err.strip(), file=sys.stderr)
        return 2
    try:
        if not wait_ready(cn):
            print("INFRA-FAIL 未就緒", file=sys.stderr)
            return 2
        _, imgid, _ = sh(["docker", "inspect", "-f", "{{.Image}}", cn])
        _, rd, _ = sh(["docker", "image", "inspect", "-f", "{{json .RepoDigests}}", imgid.strip()])
        record("digest 綁定", PINNED_DIGEST in rd, rd.strip()[:50])

        exclude = os.environ.get("LOC_MIG_EXCLUDE", "")
        files = [f for f in sorted(MIG_DIR.glob("0*.sql")) if f.name != exclude]
        for f in files:
            rc, _, e = psql(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                print("INFRA-FAIL migration %s: %s" % (f.name, e[-200:]), file=sys.stderr)
                return 2
        record("migration 套用（0001-0013）", True, "%d 檔" % len(files))

        rc, _, e = psql(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','i1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES ('{TA}','{INST}','tA','A'),('{TB}','{INST}','tB','B');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SA1}','{INST}','{TA}','sA1','A1'),('{SA2}','{INST}','{TA}','sA2','A2'),('{SB1}','{INST}','{TB}','sB1','B1');
INSERT INTO assets (id, installation_id, tenant_id, site_id, asset_code, name, asset_type) VALUES
 ('{ASSET_A}','{INST}','{TA}','{SA1}','AST','A','equipment');
-- superuser 直插 floor/zone（繞 RLS 以建基準資料）
INSERT INTO floors (id, installation_id, tenant_id, site_id, code, name, level_number, scale_m_per_unit) VALUES
 ('{FA1}','{INST}','{TA}','{SA1}','F1','Floor1',1.0,0.05);
INSERT INTO zones (id, installation_id, tenant_id, site_id, floor_id, code, name, zone_type, polygon_local) VALUES
 ('{ZA1}','{INST}','{TA}','{SA1}','{FA1}','Z1','Zone1','normal',
  ST_GeomFromText('POLYGON((0 0,0 10,10 10,10 0,0 0))',0));
""")
        record("seed 兩租戶＋floor/zone 基準", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        # ── ALLOW ──
        r = run_as_api(cn, CTX_A, "INSERT INTO floors (installation_id,tenant_id,site_id,code,name,level_number,scale_m_per_unit) VALUES (app.current_installation(),app.current_tenant(),'%s','F2','F2',-1.5,0.05); SELECT 'ok';" % SA1)
        record("ALLOW app_api 建合法 floor（負樓層/小數）", last(r[1]) == "ok", r[2].strip()[-60:])
        r = run_as_api(cn, CTX_A, "INSERT INTO zones (installation_id,tenant_id,site_id,floor_id,code,name,zone_type,polygon_local) VALUES (app.current_installation(),app.current_tenant(),'%s','%s','Z2','Z2','home',ST_GeomFromText('POLYGON((0 0,0 5,5 5,5 0,0 0))',0)); SELECT 'ok';" % (SA1, FA1))
        record("ALLOW app_api 建合法 zone", last(r[1]) == "ok", r[2].strip()[-60:])

        # ── DENY：floors CHECK/UNIQUE/NN/FK ──
        deny(cn, CTX_A, "INSERT INTO floors (installation_id,tenant_id,site_id,code,name,level_number,scale_m_per_unit,rotation_deg) VALUES (app.current_installation(),app.current_tenant(),'%s','FR','FR',0,0.05,181);" % SA1, "23514", "DENY rotation_deg 181 → 23514")
        deny(cn, CTX_A, "INSERT INTO floors (installation_id,tenant_id,site_id,code,name,level_number,scale_m_per_unit) VALUES (app.current_installation(),app.current_tenant(),'%s','FS','FS',0,0);" % SA1, "23514", "DENY scale<=0 → 23514")
        deny(cn, CTX_A, "INSERT INTO floors (installation_id,tenant_id,site_id,code,name,level_number,scale_m_per_unit,status) VALUES (app.current_installation(),app.current_tenant(),'%s','FB','FB',0,0.05,'bogus');" % SA1, "23514", "DENY status 非列舉 → 23514")
        deny(cn, CTX_A, "INSERT INTO floors (installation_id,tenant_id,site_id,code,name,level_number,scale_m_per_unit) VALUES (app.current_installation(),app.current_tenant(),'%s','F1','dup',9,0.05);" % SA1, "23505", "DENY 同站重複 code → 23505")
        deny(cn, CTX_A, "INSERT INTO floors (installation_id,tenant_id,site_id,code,name,level_number,scale_m_per_unit) VALUES (app.current_installation(),app.current_tenant(),'%s','F1b','dup',1.0,0.05);" % SA1, "23505", "DENY 同站重複 level_number → 23505")
        deny(cn, CTX_A, "INSERT INTO floors (installation_id,tenant_id,site_id,code,name,level_number,scale_m_per_unit) VALUES (app.current_installation(),app.current_tenant(),'%s','FX','FX',0,0.05);" % SB1, "23503", "DENY floor 指他租戶 site → 23503")

        # ── DENY：zones enum/polygon/FK ──
        deny(cn, CTX_A, "INSERT INTO zones (installation_id,tenant_id,site_id,floor_id,code,name,zone_type,polygon_local) VALUES (app.current_installation(),app.current_tenant(),'%s','%s','ZB','ZB','bogus',ST_GeomFromText('POLYGON((0 0,0 1,1 1,1 0,0 0))',0));" % (SA1, FA1), "23514", "DENY zone_type 非列舉 → 23514")
        deny(cn, CTX_A, "INSERT INTO zones (installation_id,tenant_id,site_id,floor_id,code,name,zone_type,polygon_local) VALUES (app.current_installation(),app.current_tenant(),'%s','%s','ZSI','ZSI','normal',ST_GeomFromText('POLYGON((0 0,10 10,0 10,10 0,0 0))',0));" % (SA1, FA1), "23514", "DENY 自交 polygon → 23514")
        deny(cn, CTX_A, "INSERT INTO zones (installation_id,tenant_id,site_id,floor_id,code,name,zone_type,polygon_local) VALUES (app.current_installation(),app.current_tenant(),'%s','%s','Z1','dup','normal',ST_GeomFromText('POLYGON((0 0,0 1,1 1,1 0,0 0))',0));" % (SA1, FA1), "23505", "DENY 同樓層重複 code → 23505")

        # ── DENY：複合 FK（assets.home_zone / observations.floor / estimates zone-needs-floor）──
        deny(cn, CTX_A, "UPDATE assets SET home_zone_id='%s' WHERE id='%s';" % ("20000000-0000-0000-0000-0000000000ff", ASSET_A), "23503", "DENY home_zone_id 指不存在 zone → 23503")
        r = run_as_api(cn, CTX_A, "UPDATE assets SET home_zone_id='%s' WHERE id='%s'; SELECT 'ok';" % (ZA1, ASSET_A))
        record("ALLOW home_zone_id 指同站 zone", last(r[1]) == "ok", r[2].strip()[-60:])

        # position_estimates zone_needs_floor CHECK（zone_id→需 floor_id）：驗約束已建（結構/dependency；整列觸發需完整 profile/obs 相依，另於 domain 層保證）。
        _, zcc, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                        "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname='position_estimates_zone_needs_floor';"])
        record("position_estimates zone_needs_floor CHECK 已建（zone_id IS NULL OR floor_id IS NOT NULL）",
               "zone_id IS NULL" in zcc and "floor_id IS NOT NULL" in zcc, zcc.strip()[-70:])

        # ── sites.boundary ──
        deny(cn, CTX_A, "UPDATE sites SET boundary=ST_GeogFromText('POLYGON((0 0,10 10,0 10,10 0,0 0))') WHERE id='%s';" % SA1, "23514", "DENY sites.boundary 自交 → 23514")
        _, gi, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc", "SELECT count(*) FROM pg_indexes WHERE indexname IN ('sites_boundary_gist','zones_polygon_gist');"])
        record("GiST 索引建立（sites.boundary＋zones.polygon）", last(gi) == "2", "n=" + last(gi))

        # ── RLS isolation ──
        _, ab, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM floors WHERE tenant_id='%s';" % TB)
        record("RLS：A 看不到 B 的 floors（0）", last(ab) == "0", "A見B=" + last(ab))

        # ── MUTATION：關 floors RLS → A 穿透見 B → 復原 ──
        psql(cn, "INSERT INTO floors (id,installation_id,tenant_id,site_id,code,name,level_number,scale_m_per_unit) VALUES ('f0000000-0000-0000-0000-0000000000b1','%s','%s','%s','FB1','FB1',1,0.05);" % (INST, TB, SB1))
        try:
            sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc", "ALTER TABLE floors DISABLE ROW LEVEL SECURITY"])
            _, mp, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM floors WHERE tenant_id='%s';" % TB)
            record("MUTATION 關 floors RLS → A 穿透見 B（>=1）", last(mp) not in ("0", ""), "A見B=" + last(mp))
        finally:
            sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc", "ALTER TABLE floors ENABLE ROW LEVEL SECURITY"])
            sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc", "ALTER TABLE floors FORCE ROW LEVEL SECURITY"])
        _, mp2, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM floors WHERE tenant_id='%s';" % TB)
        record("復原後 → A 又看不到 B（0）（承重閉合）", last(mp2) == "0", "A見B=" + last(mp2))

        # ── zones 其餘 CHECK（entry/exit dwell、hysteresis、status）每約束紅 ──
        deny(cn, CTX_A, "INSERT INTO zones (installation_id,tenant_id,site_id,floor_id,code,name,zone_type,polygon_local,entry_dwell_sec) VALUES (app.current_installation(),app.current_tenant(),'%s','%s','ZD','ZD','normal',ST_GeomFromText('POLYGON((0 0,0 1,1 1,1 0,0 0))',0),301);" % (SA1, FA1), "23514", "DENY zones entry_dwell_sec 301 → 23514")
        deny(cn, CTX_A, "INSERT INTO zones (installation_id,tenant_id,site_id,floor_id,code,name,zone_type,polygon_local,hysteresis_units) VALUES (app.current_installation(),app.current_tenant(),'%s','%s','ZH','ZH','normal',ST_GeomFromText('POLYGON((0 0,0 1,1 1,1 0,0 0))',0),-1);" % (SA1, FA1), "23514", "DENY zones hysteresis_units -1 → 23514")
        deny(cn, CTX_A, "INSERT INTO zones (installation_id,tenant_id,site_id,floor_id,code,name,zone_type,polygon_local,status) VALUES (app.current_installation(),app.current_tenant(),'%s','%s','ZST','ZST','normal',ST_GeomFromText('POLYGON((0 0,0 1,1 1,1 0,0 0))',0),'draft');" % (SA1, FA1), "23514", "DENY zones status 'draft'（僅 active/inactive）→ 23514")
        # 真跨站 home_zone：seed SA2 之 floor+zone，asset(於 SA1) 指 SA2 的 zone → 複合 (tenant,site,zone) 不符 → 23503
        psql(cn, "INSERT INTO floors (id,installation_id,tenant_id,site_id,code,name,level_number,scale_m_per_unit) VALUES ('f0000000-0000-0000-0000-0000000000a2','%s','%s','%s','FA2','FA2',1,0.05); INSERT INTO zones (id,installation_id,tenant_id,site_id,floor_id,code,name,zone_type,polygon_local) VALUES ('20000000-0000-0000-0000-0000000000a2','%s','%s','%s','f0000000-0000-0000-0000-0000000000a2','ZA2','ZA2','normal',ST_GeomFromText('POLYGON((0 0,0 1,1 1,1 0,0 0))',0));" % (INST, TA, SA2, INST, TA, SA2))
        deny(cn, CTX_A, "UPDATE assets SET home_zone_id='20000000-0000-0000-0000-0000000000a2' WHERE id='%s';" % ASSET_A, "23503", "DENY home_zone 指同租戶他站(SA2) zone → 23503（複合 site 不符）")

        # ── 複合 FK 結構＋子分割繼承（分割表觸發需完整 batch/device 相依，改以 pg_constraint 承重 FK 已建並繼承）──
        _, fkp, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                        "SELECT count(DISTINCT conname) FROM pg_constraint WHERE contype='f' AND conname IN ('observations_floor_fk','position_estimates_floor_fk','position_estimates_zone_fk','assets_home_zone_fk');"])
        record("複合 FK 已建（observations.floor／estimates.floor,zone／assets.home_zone 共 4）", last(fkp) == "4", "n=" + last(fkp))
        _, fkc, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                        "SELECT count(*) FROM pg_constraint WHERE contype='f' AND confrelid='floors'::regclass AND conrelid IN ('observations_2026_10'::regclass,'position_estimates_2026_10'::regclass);"])
        record("複合 FK 繼承至子分割（observations_2026_10／position_estimates_2026_10 皆有指向 floors 之 FK）", last(fkc) == "2", "n=" + last(fkc))

        # ── 授權：app_api 不得 DELETE ──
        deny(cn, CTX_A, "DELETE FROM floors WHERE id='%s';" % FA1, "42501", "DENY app_api DELETE floors → 42501")

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "") for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for x in results if x[1]), len(results))
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-GEOMETRY" / "commands" / "verify-geometry-db-summary.txt"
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
        sh(["docker", "rm", "-f", cn])


if __name__ == "__main__":
    sys.exit(main())
