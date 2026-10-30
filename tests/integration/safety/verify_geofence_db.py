#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-GEOFENCE-DWELL-EVENTS（DB 層承重）：event_type 擴充＋geofence_zone_state＋zone 命中 四面活證（SQL 級）。

taskId: location-platform-geofence-dwell-events-20261030｜risk: L
延續 verify_subject_ref_db.py 模式：固定 digest 容器、套完整 0001-00NN（排除任一＝dependency FAIL）、app_api 情境、
斷言精確 SQLSTATE／affected rows（不只看非零 exit）。本卡新增（migration 0022）：
  - safety_events.event_type CHECK 加 geofence_enter/geofence_exit/dwell（舊值不破）
  - geofence_zone_state（每 asset 圍籬狀態；FORCE RLS＋tenant-composite FK 綁 assets/zones）

四面（每套含故意違規被擋之活證＋陰性對照）：
  ALLOW      ：點落 zone 多邊形內 → ST_Contains 命中回該 zone；geofence_zone_state upsert 成功；geofence_enter 事件可落庫
  DEPENDENCY ：點在所有多邊形外 → 命中回 0 列、不報錯；舊 event_type（sos）仍可落庫
  DENY       ：A 情境把 geofence_zone_state tenant 寫成 B → RLS WITH CHECK 42501；指 B asset/zone → 複合 FK 23503
  MUTATION   ：event_type 非列舉 → 23514；竄改 confirmed_zone 指 B zone → 23503；陰性對照同租戶成功
  （另：RLS 跨租戶不可見 geofence_zone_state）

退出碼：全 PASS=0；任一 FAIL 或基礎設施問題=非零。LOC_MIG_EXCLUDE=0022_geofence_dwell_events.sql 可產生置入前 red。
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

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
SITE_A1 = "50000000-0000-0000-0000-0000000000a1"
SITE_B1 = "50000000-0000-0000-0000-0000000000b1"
DEV_A = "d9000000-0000-0000-0000-0000000000a1"
DEV_B = "d9000000-0000-0000-0000-0000000000b1"
ASSET_A = "a9000000-0000-0000-0000-0000000000a1"
ASSET_A2 = "a9000000-0000-0000-0000-0000000000a2"  # 同租戶 A 第二 asset（無既有狀態列，隔離 zone FK）
ASSET_B = "a9000000-0000-0000-0000-0000000000b1"
FLOOR_A = "41000000-0000-0000-0000-0000000000a1"
FLOOR_B = "41000000-0000-0000-0000-0000000000b1"
ZONE_A = "21000000-0000-0000-0000-0000000000a1"
ZONE_B = "21000000-0000-0000-0000-0000000000b1"
POLY = "POLYGON((0 0,0 10,10 10,10 0,0 0))"  # 含點 (5,5)、不含 (50,50)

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


def sqlstate_of(err):
    for ln in err.splitlines():
        if "GOTSQLSTATE=" in ln:
            return ln.split("GOTSQLSTATE=")[1].strip()
    return ""


def deny(cn, ctx, tail, expect, name):
    do = ("DO $$ BEGIN %s RAISE EXCEPTION 'NO_ERROR'; "
          "EXCEPTION WHEN OTHERS THEN RAISE NOTICE 'GOTSQLSTATE=%%', SQLSTATE; END $$;" % tail)
    _, _, err = run_as_api(cn, ctx, do)
    got = sqlstate_of(err)
    record(name, got == expect, "SQLSTATE=" + got + " (expect " + expect + ")")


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


def contains_sql(site, floor, x, y):
    # 對齊 adapter zone_containing（ST_Contains + ST_SetSRID(ST_MakePoint,0)）。
    return ("SELECT id FROM zones WHERE site_id='%s' AND floor_id='%s' "
            "AND ST_Contains(polygon_local, ST_SetSRID(ST_MakePoint(%s,%s),0)) "
            "ORDER BY priority DESC, id ASC LIMIT 1;" % (site, floor, x, y))


def ins_gfs(asset, confirmed_zone, *, tenant_literal=None, candidate_zone=None):
    te = "'%s'" % tenant_literal if tenant_literal else "app.current_tenant()"
    cz = "'%s'" % confirmed_zone if confirmed_zone else "NULL"
    cs = "now()" if confirmed_zone else "NULL"
    ndz = "'%s'" % candidate_zone if candidate_zone else "NULL"
    nds = "now()" if candidate_zone else "NULL"
    return ("INSERT INTO geofence_zone_state "
            "(installation_id, tenant_id, asset_id, confirmed_zone_id, confirmed_since, "
            " candidate_zone_id, candidate_since, dwell_emitted) VALUES "
            "(app.current_installation(), %s, '%s', %s, %s, %s, %s, false);"
            % (te, asset, cz, cs, ndz, nds))


def ins_event(eid, etype, *, asset=None, zone=None, floor=None):
    cols = ["id", "installation_id", "tenant_id", "device_id", "event_type", "trigger_source",
            "severity", "dedupe_key", "first_detected_at", "last_detected_at", "rule_version"]
    vals = ["'%s'" % eid, "app.current_installation()", "app.current_tenant()", "'%s'" % DEV_A,
            "'%s'" % etype, "'auto_rule'", "'warning'", "'%s'" % eid, "now()", "now()", "'geofence-v1'"]
    if asset:
        cols.append("asset_id"); vals.append("'%s'" % asset)
    if zone:
        cols.append("zone_id"); vals.append("'%s'" % zone)
    if floor:
        cols.append("floor_id"); vals.append("'%s'" % floor)
    return "INSERT INTO safety_events (%s) VALUES (%s);" % (", ".join(cols), ", ".join(vals))


def main():
    external = os.environ.get("LOC_DB_CONTAINER")
    own = external is None
    cn = external or ("loc-geofence-db-%d" % int(time.time()))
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

        full = [f.name for f in sorted(MIG_DIR.glob("0*.sql"))]
        excl = set(x.strip() for x in os.environ.get("LOC_MIG_EXCLUDE", "").split(",") if x.strip())
        files = [f for f in sorted(MIG_DIR.glob("0*.sql")) if f.name not in excl]
        if [f.name for f in files] != full:
            record("dependency：完整套用全部 migration（無排除）", False, "缺=%s" % sorted(excl))
        else:
            record("dependency：完整套用全部 migration（%d 檔、含 0022、無排除）" % len(full), True)
        for f in files:
            rc, _, e = psql_script(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                record("migration 套用 " + f.name, False, (e.strip().splitlines() or ["rc=%d" % rc])[-1])
                return 1
        record("migration 套用（含 0022_geofence_dwell_events）", True)

        # 0022 結構實地存在（避免假綠）：geofence_zone_state 表＋event_type 新列舉。
        _, tq, _ = run_as_api(cn, "", "SELECT to_regclass('public.geofence_zone_state') IS NOT NULL;")
        record("0022 geofence_zone_state 表存在", last(tq) == "t", "got=" + last(tq))

        rc, _, e = psql_script(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES
 ('{TA}','{INST}','tenantA','A'),('{TB}','{INST}','tenantB','B');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A1}','{INST}','{TA}','siteA1','Site A1'),('{SITE_B1}','{INST}','{TB}','siteB1','Site B1');
INSERT INTO devices (id, installation_id, tenant_id, site_id, device_code) VALUES
 ('{DEV_A}','{INST}','{TA}','{SITE_A1}','SN-A'),('{DEV_B}','{INST}','{TB}','{SITE_B1}','SN-B');
INSERT INTO assets (id, installation_id, tenant_id, asset_type, asset_code, name, site_id) VALUES
 ('{ASSET_A}','{INST}','{TA}','person','assetA','Asset A','{SITE_A1}'),
 ('{ASSET_A2}','{INST}','{TA}','person','assetA2','Asset A2','{SITE_A1}'),
 ('{ASSET_B}','{INST}','{TB}','person','assetB','Asset B','{SITE_B1}');
INSERT INTO floors (id, installation_id, tenant_id, site_id, code, name, level_number, scale_m_per_unit) VALUES
 ('{FLOOR_A}','{INST}','{TA}','{SITE_A1}','F1','Floor A1',1,1.0),
 ('{FLOOR_B}','{INST}','{TB}','{SITE_B1}','F1','Floor B1',1,1.0);
INSERT INTO zones (id, installation_id, tenant_id, site_id, floor_id, code, name, zone_type, polygon_local) VALUES
 ('{ZONE_A}','{INST}','{TA}','{SITE_A1}','{FLOOR_A}','Z1','Zone A1','normal',ST_GeomFromText('{POLY}',0)),
 ('{ZONE_B}','{INST}','{TB}','{SITE_B1}','{FLOOR_B}','Z1','Zone B1','normal',ST_GeomFromText('{POLY}',0));
""")
        record("seed 兩租戶 sites/devices/assets/floors/zones", rc == 0,
               (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        # ── ALLOW：ST_Contains 命中、狀態 upsert、geofence 事件落庫 ──
        _, hit, _ = run_as_api(cn, CTX_A, contains_sql(SITE_A1, FLOOR_A, 5, 5))
        record("ALLOW zone_containing：點(5,5) 命中 ZONE_A", last(hit) == ZONE_A, "got=" + last(hit))
        rc, _, e = run_as_api(cn, CTX_A, ins_gfs(ASSET_A, ZONE_A))
        record("ALLOW geofence_zone_state upsert（confirmed=ZONE_A）→ 成功", rc == 0,
               (e.strip().splitlines() or [""])[-1] if rc != 0 else "")
        rc, _, e = run_as_api(cn, CTX_A, ins_event("ef000000-0000-0000-0000-0000000000a1",
                                                   "geofence_enter", asset=ASSET_A, zone=ZONE_A, floor=FLOOR_A))
        record("ALLOW safety_event event_type=geofence_enter 落庫（0022 列舉）→ 成功", rc == 0,
               (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        # ── DEPENDENCY：外部點不命中、不報錯；舊 event_type 仍可落庫 ──
        _, miss, _ = run_as_api(cn, CTX_A, contains_sql(SITE_A1, FLOOR_A, 50, 50))
        record("DEPENDENCY zone_containing：點(50,50) 在多邊形外 → 0 列、不報錯", last(miss) == "", "got=" + last(miss))
        rc, _, e = run_as_api(cn, CTX_A, ins_event("ef000000-0000-0000-0000-0000000000b1",
                                                   "sos", asset=ASSET_A))
        record("DEPENDENCY 舊 event_type（sos）仍可落庫（不破舊）", rc == 0,
               (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        # ── DENY（故意違規活證）──
        deny(cn, CTX_A, ins_gfs(ASSET_A, ZONE_A, tenant_literal=TB), "42501",
             "DENY A 情境把 geofence_zone_state tenant 寫成 B → RLS WITH CHECK 42501")
        deny(cn, CTX_A, ins_gfs(ASSET_B, None), "23503",
             "DENY A 指 B asset 寫 geofence_zone_state → 複合 FK (tenant,asset) 23503")
        deny(cn, CTX_A, ins_gfs(ASSET_A2, ZONE_B), "23503",
             "DENY A（新 asset）指 B zone 當 confirmed → 複合 FK (tenant,zone) 23503")
        deny(cn, "", ins_gfs(ASSET_A, ZONE_A), "42501",
             "DENY 無情境寫 geofence_zone_state → fail-closed 42501")

        # ── MUTATION（竄改/非列舉）＋陰性對照 ──
        deny(cn, CTX_A, ins_event("ef000000-0000-0000-0000-00000000dead", "boom", asset=ASSET_A), "23514",
             "MUTATION event_type 非列舉（boom）→ CHECK 23514（0022 後仍擋）")
        # 陰性對照：同租戶改 confirmed_zone 為 A zone → 成功。
        r_ok = run_as_api(cn, CTX_A,
            "WITH u AS (UPDATE geofence_zone_state SET confirmed_zone_id='%s', confirmed_since=now(), "
            "aggregate_version=aggregate_version+1 WHERE asset_id='%s' RETURNING 1) SELECT count(*) FROM u;"
            % (ZONE_A, ASSET_A))
        record("MUTATION 陰性對照：同租戶改 confirmed_zone=A → 1 列", last(r_ok[1]) == "1", "rows=" + last(r_ok[1]))
        deny(cn, CTX_A, "UPDATE geofence_zone_state SET confirmed_zone_id='%s' WHERE asset_id='%s';"
             % (ZONE_B, ASSET_A), "23503",
             "MUTATION 竄改 confirmed_zone 指 B zone → 複合 FK 23503")

        # ── RLS：B 看不到 A 的 geofence_zone_state ──
        _, bview, _ = run_as_api(cn, CTX_B,
            "SELECT count(*) FROM geofence_zone_state WHERE asset_id='%s';" % ASSET_A)
        record("RLS：B 查不到 A 的 geofence_zone_state（0）", last(bview) == "0", "B見A=" + last(bview))

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for r in results if r[1]), len(results))
        out_f = (PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-GEOFENCE-DWELL-EVENTS"
                 / "commands" / "verify-geofence-db-summary.txt")
        try:
            publish_evidence_text(
                out_f, summary + "\n產生時間(本機)：" + time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                evidence_root=PLATFORM_ROOT / "qf" / "evidence")
        except EvidencePublishError as ex:
            print("WARN summary: %s" % ex, file=sys.stderr)
        print("\n" + summary, flush=True)
        return 0 if ok else 1
    finally:
        if own:
            sh(["docker", "rm", "-f", cn])


if __name__ == "__main__":
    sys.exit(main())
