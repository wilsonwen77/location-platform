#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T07A observation_batches／observations（月分割）schema/RLS/複合 FK/約束/分割 真庫承重（SQL 級）。

延續 T06A verify_bindings_db.py 模式：固定 digest 容器、套 0001-0010、app_api 情境、直接斷言 SQLSTATE。
承重：
  observation_batches（§5.1）：item_count 1-100、seq_end>=start、ingest_status 列舉、unique(device_id,id)、
    複合 FK (tenant,device) 23503。
  observations（§5.2，分割）：source_type/motion_state 列舉、lat/long 範圍＋成對、accuracy/rssi/battery 範圍、
    ble_associated_gps 需 companion_tag_seen_at、unique(observed_at,device,seq)、複合 FK (tenant,site)/(tenant,device)/
    (device,batch)→batches 23503；observed_at 月分割路由（Oct→_2026_10、Nov→_2026_11）。
  共通：RLS 隔離（A 看不到 B）、不採信 body（WITH CHECK）、無情境 fail-closed、mutation（關 observations RLS→穿透→復原又擋）。

LOC_MIG_EXCLUDE=0010_observations_partitioned.sql 可產生「置入前」可重現 red。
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
DEV_A = "d6000000-0000-0000-0000-0000000000a1"
DEV_B = "d6000000-0000-0000-0000-0000000000b1"
BATCH_A = "e1000000-0000-0000-0000-0000000000a1"
BATCH_A2 = "e1000000-0000-0000-0000-0000000000a2"
BATCH_B = "e1000000-0000-0000-0000-0000000000b1"
H64 = "a" * 64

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


def ins_batch(bid, device_id, *, item_count=5, seq_start=0, seq_end=4, status="accepted", tenant_literal=None):
    te = "'%s'" % tenant_literal if tenant_literal else "app.current_tenant()"
    return ("INSERT INTO observation_batches "
            "(id, installation_id, tenant_id, device_id, sent_at, sequence_start, sequence_end, item_count, payload_sha256, ingest_status) "
            "VALUES ('%s', app.current_installation(), %s, '%s', now(), %d, %d, %d, '%s', '%s');"
            % (bid, te, device_id, seq_start, seq_end, item_count, H64, status))


def ins_obs(device_id, batch_id, site_id, *, seq=1, observed="2026-10-15 00:00:00+00", source="gps",
            lat="25.0", lon="121.5", accuracy="5.0", rssi="NULL", battery="80.0", motion="still",
            companion="NULL", tenant_literal=None):
    te = "'%s'" % tenant_literal if tenant_literal else "app.current_tenant()"
    latv = "NULL" if lat == "NULL" else lat
    lonv = "NULL" if lon == "NULL" else lon
    accv = "NULL" if accuracy == "NULL" else accuracy
    compv = "NULL" if companion == "NULL" else "'%s'" % companion
    return ("INSERT INTO observations "
            "(installation_id, tenant_id, site_id, batch_id, device_id, sequence_no, source_type, observed_at, "
            " latitude, longitude, accuracy_m, rssi_dbm, battery_pct, motion_state, companion_tag_seen_at) "
            "VALUES (app.current_installation(), %s, '%s', '%s', '%s', %d, '%s', '%s', %s, %s, %s, %s, %s, '%s', %s);"
            % (te, site_id, batch_id, device_id, seq, source, observed, latv, lonv, accv, rssi, battery, motion, compv))


def deny(cn, ctx, tail, expect, name):
    do = ("DO $$ BEGIN %s RAISE EXCEPTION 'NO_ERROR'; "
          "EXCEPTION WHEN OTHERS THEN RAISE NOTICE 'GOTSQLSTATE=%%', SQLSTATE; END $$;" % tail)
    _, _, err = run_as_api(cn, ctx, do)
    record(name, ("GOTSQLSTATE=" + expect) in err, (err.strip().splitlines() or [""])[-1][-90:])


def main():
    external = os.environ.get("LOC_DB_CONTAINER")
    own = external is None
    cn = external or ("loc-t07a-obs-db-%d" % int(time.time()))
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
        record("migration 0001-0010 乾淨套用", True, "%d 檔" % len(files))

        rc, _, e = psql_script(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES
 ('{TA}','{INST}','tenantA','A'),('{TB}','{INST}','tenantB','B');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A1}','{INST}','{TA}','siteA1','Site A1'),('{SITE_B1}','{INST}','{TB}','siteB1','Site B1');
INSERT INTO devices (id, installation_id, tenant_id, site_id, device_code) VALUES
 ('{DEV_A}','{INST}','{TA}','{SITE_A1}','SN-A'),('{DEV_B}','{INST}','{TB}','{SITE_B1}','SN-B');
""")
        record("seed 兩租戶 sites/devices", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        # ALLOW batch + observation（A）。
        rc, _, e = run_as_api(cn, CTX_A, ins_batch(BATCH_A, DEV_A))
        record("ALLOW A 建 observation_batch → 成功", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")
        rc, _, e = run_as_api(cn, CTX_A, ins_obs(DEV_A, BATCH_A, SITE_A1, seq=1, observed="2026-10-15 00:00:00+00"))
        record("ALLOW A 建 observation（Oct）→ 成功", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")
        rc, _, e = run_as_api(cn, CTX_A, ins_obs(DEV_A, BATCH_A, SITE_A1, seq=2, observed="2026-11-15 00:00:00+00"))
        record("ALLOW A 建 observation（Nov）→ 成功", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        # 分割路由：以父表 tableoid 證明實體落在對應月分割（app_api 持父表 SELECT 權）。
        _, o10, _ = run_as_api(cn, CTX_A, "SELECT tableoid::regclass::text FROM observations WHERE observed_at='2026-10-15 00:00:00+00';")
        record("分割路由 Oct observation 落 observations_2026_10", last(o10).endswith("observations_2026_10"), "tbl=" + last(o10))
        _, o11, _ = run_as_api(cn, CTX_A, "SELECT tableoid::regclass::text FROM observations WHERE observed_at='2026-11-15 00:00:00+00';")
        record("分割路由 Nov observation 落 observations_2026_11", last(o11).endswith("observations_2026_11"), "tbl=" + last(o11))

        # ISOLATION：B 看不到 A。
        rc, _, _ = run_as_api(cn, CTX_B, ins_batch(BATCH_B, DEV_B))
        _, cb, _ = run_as_api(cn, CTX_B, "SELECT count(*) FROM observation_batches;")
        record("ISOLATION B 只見自己 batch（1）", last(cb) == "1", "B=" + last(cb))
        _, ca, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM observations;")
        record("ISOLATION A 只見自己 observations（2）", last(ca) == "2", "A=" + last(ca))
        _, cbo, _ = run_as_api(cn, CTX_B, "SELECT count(*) FROM observations;")
        record("ISOLATION B 看不到 A 的 observations（0）", last(cbo) == "0", "B=" + last(cbo))

        # batch CHECK/unique。
        deny(cn, CTX_A, ins_batch("e1000000-0000-0000-0000-0000000000c1", DEV_A, item_count=0), "23514",
             "DENY batch item_count=0 → 23514")
        deny(cn, CTX_A, ins_batch("e1000000-0000-0000-0000-0000000000c2", DEV_A, item_count=101), "23514",
             "DENY batch item_count=101 → 23514")
        deny(cn, CTX_A, ins_batch("e1000000-0000-0000-0000-0000000000c3", DEV_A, seq_start=10, seq_end=5), "23514",
             "DENY batch sequence_end<start → 23514")
        deny(cn, CTX_A, ins_batch("e1000000-0000-0000-0000-0000000000c4", DEV_A, status="bogus"), "23514",
             "DENY batch ingest_status 非列舉 → 23514")
        deny(cn, CTX_A, ins_batch(BATCH_A, DEV_A), "23505",
             "DENY batch 同 (device,id) 重複 → 23505（冪等鍵唯一）")
        deny(cn, CTX_A, ins_batch("e1000000-0000-0000-0000-0000000000c5", DEV_B), "23503",
             "DENY A 的 batch 指 B 的 device → 複合 FK 23503")

        # observation CHECK。
        deny(cn, CTX_A, ins_obs(DEV_A, BATCH_A, SITE_A1, seq=11, lat="999"), "23514",
             "DENY observation latitude 超範圍 → 23514")
        deny(cn, CTX_A, ins_obs(DEV_A, BATCH_A, SITE_A1, seq=12, lat="25.0", lon="NULL"), "23514",
             "DENY observation lat 有 long 無（成對）→ 23514")
        deny(cn, CTX_A, ins_obs(DEV_A, BATCH_A, SITE_A1, seq=13, accuracy="-1"), "23514",
             "DENY observation accuracy_m<0 → 23514")
        deny(cn, CTX_A, ins_obs(DEV_A, BATCH_A, SITE_A1, seq=14, rssi="99"), "23514",
             "DENY observation rssi 超範圍 → 23514")
        deny(cn, CTX_A, ins_obs(DEV_A, BATCH_A, SITE_A1, seq=15, battery="200"), "23514",
             "DENY observation battery_pct>100 → 23514")
        deny(cn, CTX_A, ins_obs(DEV_A, BATCH_A, SITE_A1, seq=16, source="bogus"), "23514",
             "DENY observation source_type 非列舉 → 23514")
        deny(cn, CTX_A, ins_obs(DEV_A, BATCH_A, SITE_A1, seq=17, source="ble_associated_gps", companion="NULL"), "23514",
             "DENY ble_associated_gps 無 companion_tag_seen_at → 23514")
        deny(cn, CTX_A, ins_obs(DEV_A, BATCH_A, SITE_A1, seq=1, observed="2026-10-15 00:00:00+00"), "23505",
             "DENY observation 同 (observed_at,device,seq) 重複 → 23505")
        deny(cn, CTX_A, ins_obs(DEV_A, "e1000000-0000-0000-0000-0000000000f9", SITE_A1, seq=18), "23503",
             "DENY observation batch_id 不存在 → 複合 FK 23503")
        deny(cn, CTX_A, ins_obs(DEV_A, BATCH_A, SITE_B1, seq=19), "23503",
             "DENY A 的 observation 指 B 的 site → 複合 FK 23503")
        deny(cn, CTX_A, ins_obs(DEV_B, BATCH_B, SITE_A1, seq=20), "23503",
             "DENY A 的 observation 指 B 的 device → 複合 FK (tenant,device) 23503")
        deny(cn, CTX_A, ins_obs(DEV_A, BATCH_A, SITE_A1, seq=21, lon="999"), "23514",
             "DENY observation longitude 超範圍 → 23514")
        deny(cn, CTX_A, ins_obs(DEV_A, BATCH_A, SITE_A1, seq=22, motion="bogus"), "23514",
             "DENY observation motion_state 非列舉 → 23514")

        # 不採信 body：A 情境把 batch.tenant 寫成 B（device 用 B 的，FK 成立）→ WITH CHECK 擋。
        rc, _, err = run_as_api(cn, CTX_A, ins_batch("e1000000-0000-0000-0000-0000000000d1", DEV_B, tenant_literal=TB))
        record("DENY A 情境把 batch.tenant 寫成 B → RLS WITH CHECK 擋（不採信 body）",
               rc != 0 and "row-level security" in err, "rc=%d" % rc)
        # 無情境 fail-closed。
        rc, _, _ = run_as_api(cn, "", ins_batch("e1000000-0000-0000-0000-0000000000d2", DEV_A))
        record("DENY 無情境建 batch → fail-closed", rc != 0, "rc=%d" % rc)

        # MUTATION：關 observations RLS → A 穿透見 B（先讓 B 建一筆 obs）→ 復原又擋。
        run_as_api(cn, CTX_B, ins_obs(DEV_B, BATCH_B, SITE_B1, seq=1, observed="2026-10-16 00:00:00+00"))
        _, abv, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM observations WHERE tenant_id='%s';" % TB)
        record("RLS：A 看不到 B 的 observations（0）", last(abv) == "0", "A見B=" + last(abv))
        try:
            rc_d, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                             "ALTER TABLE observations DISABLE ROW LEVEL SECURITY"])
            record("mutation 前置：關 observations RLS", rc_d == 0)
            _, ap, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM observations WHERE tenant_id='%s';" % TB)
            record("MUTATION 關 RLS → A 穿透見 B 的 observations（>=1）", last(ap) not in ("0", ""), "A見B=" + last(ap))
        finally:
            sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                "ALTER TABLE observations ENABLE ROW LEVEL SECURITY"])
            rc_f, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                             "ALTER TABLE observations FORCE ROW LEVEL SECURITY"])
            record("finally 復原 observations RLS（FORCE）", rc_f == 0)
        _, ap2, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM observations WHERE tenant_id='%s';" % TB)
        record("復原後 → A 又看不到 B（0）（承重閉合）", last(ap2) == "0", "A見B=" + last(ap2))

        # 分割 pruning：Oct 查詢計畫只命中 2026_10（superuser EXPLAIN）。
        _, plan, _ = psql_script(cn, "EXPLAIN SELECT * FROM observations WHERE observed_at = '2026-10-15 00:00:00+00';")
        record("分割 pruning：Oct 查詢計畫含 observations_2026_10、不含 _2026_11",
               ("observations_2026_10" in plan) and ("observations_2026_11" not in plan), plan.replace("\n", " ")[:90])
        # 分割 detach + retention drop 可重播（superuser；拋棄式容器）。
        rc, _, e = psql_script(cn, "ALTER TABLE observations DETACH PARTITION observations_2026_11; DROP TABLE observations_2026_11;")
        record("分割 detach+retention drop 可重播（rc0；父表仍在）", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")
        _, parent_ok, _ = psql_script(cn, "SELECT to_regclass('public.observations') IS NOT NULL;")
        record("detach 後父表 observations 仍存在", "t" in parent_ok.lower(), parent_ok.strip()[:20])

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for r in results if r[1]), len(results))
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-T07A" / "commands" / "verify-observations-db-summary.txt"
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
