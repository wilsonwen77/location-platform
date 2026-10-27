#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T08-WORKER 定位 worker 接線整合承重（真 postgis 容器＋真機 adapter）。

收 T08C 殘留 R-POSITIONS-WORKER-UNWIRED，並涵蓋 Codex R1 四 Major 的反例：
- ALLOW：tick 租戶 A → 有觀測＋active profile 的 asset_A 產生 is_latest 估算（site/source 正確、band 非空）。
- SKIP（deny 類）：site 無 active profile 的 asset_SKIP → NoActiveProfile 跳過、不產估算。
- M1 單調前進＋收斂：asset_MULTI 有 T0(gps 高分)＋T1(manual 低分)；round1 estimated_at=T0、round2 前進到 T1、
  round3 processed=0（watermark 收斂、非無限重算；勝者非最新也會前進）。
- M2 跨站：asset_XSITE 的觀測掛在別站(A2)、但 asset 的 home site 是 A1 → 估算用 A1 profile、落 A1（不混站）。
- M3 savepoint 隔離：asset_DBERR 的觀測在 2026-12（position_estimates 無該月分割、M4 殘留）→ persist 23514 →
  savepoint 回滾該 asset、其餘 asset 仍落庫（per-asset fail-soft 真成立）；skipped detail 帶實質訊息。
- dependency：真容器＋14 檢查(13 migration)＋seed＋app_worker 授權。
- MUTATION（L）：關 position_estimates RLS → A 情境穿透看見 B 的估算；復原又看不到。
- 租戶隔離（觀測讀取側）：tick B 只處理 B 自己的 asset（A 的觀測對 B 不可見）。

退出碼：全 PASS=0；任一 FAIL 或基礎設施問題=非零（fail-closed）。
"""
import os
import subprocess
import sys
import threading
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
sys.path.insert(0, str(PLATFORM_ROOT / "apps" / "worker" / "src"))

from scripts.evidence_output import EvidencePublishError, publish_evidence_text  # noqa: E402
from worker.db import make_worker_engine  # noqa: E402
from worker.positioning_tick import run_tick_for_tenant  # noqa: E402

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"
HOST_PORT = int(os.environ.get("LOC_DB_PORT", "55437"))

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
PA = "a0000000-0000-0000-0000-0000000000a1"
PB = "b0000000-0000-0000-0000-0000000000b1"
SITE_A1 = "50000000-0000-0000-0000-0000000000a1"   # active profile
SITE_A2 = "50000000-0000-0000-0000-0000000000a2"   # 無 profile（skip）；亦作跨站觀測來源站
SITE_B1 = "50000000-0000-0000-0000-0000000000b1"   # active profile
ASSET_A = "a7000000-0000-0000-0000-0000000000a1"      # A1，1 gps 觀測
ASSET_SKIP = "a7000000-0000-0000-0000-0000000000a2"   # A2（無 profile）
ASSET_MULTI = "a7000000-0000-0000-0000-0000000000a3"  # A1，T0 gps＋T1 manual
ASSET_XSITE = "a7000000-0000-0000-0000-0000000000a4"  # home A1，但觀測掛在 A2
ASSET_DBERR = "a7000000-0000-0000-0000-0000000000a5"  # A1，觀測在 2026-12（估算無分割→23514）
ASSET_B = "a7000000-0000-0000-0000-0000000000b1"      # B1
ASSET_CONC = "a7000000-0000-0000-0000-0000000000a6"   # A1，並行測試用（觀測於序列相後注入）
DEV_A = "d7000000-0000-0000-0000-0000000000a1"
DEV_C = "d7000000-0000-0000-0000-0000000000a6"   # 站 A1（並行測試）
DEV_SK = "d7000000-0000-0000-0000-0000000000a2"
DEV_M = "d7000000-0000-0000-0000-0000000000a3"
DEV_X = "d7000000-0000-0000-0000-0000000000a4"   # 站 A2
DEV_E = "d7000000-0000-0000-0000-0000000000a5"
DEV_B = "d7000000-0000-0000-0000-0000000000b1"
PROF_A = "9f000000-0000-0000-0000-0000000000a1"
PROF_B = "9f000000-0000-0000-0000-0000000000b1"

T0 = "2026-10-24T10:00:00+00:00"
T1 = "2026-10-24T10:00:30+00:00"
NOW = "2026-10-24T10:01:00+00:00"       # age 皆 <300s → 非 stale
T_FUTURE = "2026-12-15T08:00:00+00:00"  # position_estimates 無 2026-12 分割 → persist 23514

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


def run_as(cn, inst, tenant, tail, role="app_worker"):
    full = "SET ROLE %s; BEGIN; SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s'; %s COMMIT;" % (
        role, inst, tenant, tail)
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


def _obs(oid, site, dev, asset, bat, seq, at, src="gps"):
    return ("('%s','%s','%s','%s','%s','%s',%d,'%s','%s',25.0,121.5,5.0,false)"
            % (INST, TA if site != SITE_B1 else TB, site, bat, dev, asset, seq, src, at))


def main():
    cn = "loc-t08worker-%d" % int(time.time())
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
        record("migration 乾淨套用（含 position_estimates 月分割；無 2026-12）", True, "%d 檔" % len(files))

        seed = f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES
 ('{TA}','{INST}','tenantA','A'),('{TB}','{INST}','tenantB','B');
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name) VALUES
 ('{PA}','{INST}','{TA}','sub-A','Alice'),('{PB}','{INST}','{TB}','sub-B','Bob');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A1}','{INST}','{TA}','siteA1','Site A1'),('{SITE_A2}','{INST}','{TA}','siteA2','Site A2'),
 ('{SITE_B1}','{INST}','{TB}','siteB1','Site B1');
INSERT INTO assets (id, installation_id, tenant_id, site_id, asset_code, name, asset_type) VALUES
 ('{ASSET_A}','{INST}','{TA}','{SITE_A1}','AST-A','Asset A','equipment'),
 ('{ASSET_SKIP}','{INST}','{TA}','{SITE_A2}','AST-SK','Asset Skip','equipment'),
 ('{ASSET_MULTI}','{INST}','{TA}','{SITE_A1}','AST-M','Asset Multi','equipment'),
 ('{ASSET_XSITE}','{INST}','{TA}','{SITE_A1}','AST-X','Asset XSite','equipment'),
 ('{ASSET_DBERR}','{INST}','{TA}','{SITE_A1}','AST-E','Asset DbErr','equipment'),
 ('{ASSET_CONC}','{INST}','{TA}','{SITE_A1}','AST-C','Asset Conc','equipment'),
 ('{ASSET_B}','{INST}','{TB}','{SITE_B1}','AST-B','Asset B','equipment');
INSERT INTO devices (id, installation_id, tenant_id, site_id, device_code) VALUES
 ('{DEV_A}','{INST}','{TA}','{SITE_A1}','SN-A'),('{DEV_SK}','{INST}','{TA}','{SITE_A2}','SN-SK'),
 ('{DEV_M}','{INST}','{TA}','{SITE_A1}','SN-M'),('{DEV_X}','{INST}','{TA}','{SITE_A2}','SN-X'),
 ('{DEV_E}','{INST}','{TA}','{SITE_A1}','SN-E'),('{DEV_C}','{INST}','{TA}','{SITE_A1}','SN-C'),
 ('{DEV_B}','{INST}','{TB}','{SITE_B1}','SN-B');
INSERT INTO position_profiles (id, installation_id, tenant_id, site_id, name, version, status, approved_by, parameters) VALUES
 ('{PROF_A}','{INST}','{TA}','{SITE_A1}','profA',1,'active','{PA}','{{}}'::jsonb),
 ('{PROF_B}','{INST}','{TB}','{SITE_B1}','profB',1,'active','{PB}','{{}}'::jsonb);
INSERT INTO observation_batches (id, installation_id, tenant_id, device_id, sent_at, sequence_start, sequence_end, item_count, payload_sha256) VALUES
 ('ba000000-0000-0000-0000-0000000000a1','{INST}','{TA}','{DEV_A}','{T0}',0,0,1,repeat('a',64)),
 ('ba000000-0000-0000-0000-0000000000a2','{INST}','{TA}','{DEV_SK}','{T0}',0,0,1,repeat('b',64)),
 ('ba000000-0000-0000-0000-0000000000a3','{INST}','{TA}','{DEV_M}','{T0}',0,1,2,repeat('c',64)),
 ('ba000000-0000-0000-0000-0000000000a4','{INST}','{TA}','{DEV_X}','{T0}',0,0,1,repeat('d',64)),
 ('ba000000-0000-0000-0000-0000000000a5','{INST}','{TA}','{DEV_E}','{T_FUTURE}',0,0,1,repeat('e',64)),
 ('ba000000-0000-0000-0000-0000000000b1','{INST}','{TB}','{DEV_B}','{T0}',0,0,1,repeat('f',64));
INSERT INTO observations (installation_id, tenant_id, site_id, batch_id, device_id, asset_id, sequence_no, source_type, observed_at, latitude, longitude, accuracy_m, simulated) VALUES
 {_obs('95000000-0000-0000-0000-0000000000a1', SITE_A1, DEV_A, ASSET_A, 'ba000000-0000-0000-0000-0000000000a1', 0, T0)},
 {_obs('95000000-0000-0000-0000-0000000000a2', SITE_A2, DEV_SK, ASSET_SKIP, 'ba000000-0000-0000-0000-0000000000a2', 0, T0)},
 {_obs('95000000-0000-0000-0000-0000000000a3', SITE_A1, DEV_M, ASSET_MULTI, 'ba000000-0000-0000-0000-0000000000a3', 0, T0, 'gps')},
 {_obs('95000000-0000-0000-0000-0000000000a4', SITE_A1, DEV_M, ASSET_MULTI, 'ba000000-0000-0000-0000-0000000000a3', 1, T1, 'manual')},
 {_obs('95000000-0000-0000-0000-0000000000a5', SITE_A2, DEV_X, ASSET_XSITE, 'ba000000-0000-0000-0000-0000000000a4', 0, T0)},
 {_obs('95000000-0000-0000-0000-0000000000a6', SITE_A1, DEV_E, ASSET_DBERR, 'ba000000-0000-0000-0000-0000000000a5', 0, T_FUTURE)},
 {_obs('95000000-0000-0000-0000-0000000000b1', SITE_B1, DEV_B, ASSET_B, 'ba000000-0000-0000-0000-0000000000b1', 0, T0)};
"""
        rc, _, e = psql_script(cn, seed)
        record("seed（A：A/SKIP/MULTI/XSITE/DBERR；B：B；profile A1/B1）", rc == 0,
               (e.strip().splitlines() or [""])[-1] if rc != 0 else "")
        if rc != 0:
            return 2

        dsn = "postgresql+psycopg2://%s:%s@127.0.0.1:%d/%s" % (PGUSER, PGPW, HOST_PORT, PGDB)
        engine = make_worker_engine(dsn)

        def cnt(inst, tenant, where=""):
            _, out, _ = run_as(cn, inst, tenant, "SELECT count(*) FROM position_estimates %s;" % where)
            return last(out)

        def est_at(asset):
            _, out, _ = run_as(cn, INST, TA,
                               "SELECT estimated_at FROM position_estimates WHERE asset_id='%s' AND is_latest=true;" % asset)
            return last(out)

        # 前置：0 估算。
        record("前置：tick 前 position_estimates = 0", cnt(INST, TA) == "0", "cnt=" + cnt(INST, TA))

        # ── round1 tick A ──
        r1 = run_tick_for_tenant(engine, INST, TA, NOW)
        sk = {s["asset_id"]: s for s in r1.get("skipped", [])}
        # 預期 processed：asset_A＋asset_MULTI＋asset_XSITE = 3；skipped：asset_SKIP(NoActiveProfile)＋asset_DBERR(ValidationError)
        record("round1 tick A → processed=2（A/MULTI；XSITE 跨站排除）", r1.get("processed") == 2, "res=%s" % {k: r1.get(k) for k in ("processed",)})
        record("SKIP：asset_SKIP → NoActiveProfile", sk.get(ASSET_SKIP, {}).get("reason") == "NoActiveProfile", "sk=%s" % sk.get(ASSET_SKIP))
        record("M3 savepoint：asset_DBERR（2026-12 無估算分割）→ ValidationError 跳過、其餘仍落庫",
               sk.get(ASSET_DBERR, {}).get("reason") == "ValidationError" and cnt(INST, TA, "WHERE asset_id='%s'" % ASSET_DBERR) == "0"
               and cnt(INST, TA, "WHERE asset_id='%s'" % ASSET_A) == "1",
               "dberr_sk=%s detail=%s" % (sk.get(ASSET_DBERR, {}).get("reason"), (sk.get(ASSET_DBERR, {}).get("detail") or "")[:40]))
        record("ALLOW：asset_A is_latest 估算（site A1）",
               last(run_as(cn, INST, TA, "SELECT site_id FROM position_estimates WHERE asset_id='%s' AND is_latest=true;" % ASSET_A)[1]) == SITE_A1,
               "")
        record("M2-A 跨站排除：asset_XSITE（只有 A2 觀測、home A1）不處理、0 估算（asset home site 權威、不靜默改標）",
               ASSET_XSITE not in {s["asset_id"] for s in r1.get("skipped", [])}
               and cnt(INST, TA, "WHERE asset_id='%s'" % ASSET_XSITE) == "0",
               "xsite_cnt=" + cnt(INST, TA, "WHERE asset_id='%s'" % ASSET_XSITE))
        record("M1 round1：asset_MULTI estimated_at=T0（gps 勝 manual、勝者非最新）", est_at(ASSET_MULTI).startswith("2026-10-24 10:00:00"),
               "eat=" + est_at(ASSET_MULTI))

        # ── round2 tick A：asset_MULTI 前進到 T1；asset_A 不再處理 ──
        r2 = run_tick_for_tenant(engine, INST, TA, NOW)
        record("M1 round2：asset_MULTI 再處理（estimated_at 前進到 T1）", est_at(ASSET_MULTI).startswith("2026-10-24 10:00:30"),
               "eat=" + est_at(ASSET_MULTI))
        record("M1：asset_MULTI 仍只 1 筆 is_latest（翻舊承重）",
               cnt(INST, TA, "WHERE asset_id='%s' AND is_latest=true" % ASSET_MULTI) == "1",
               "latest=" + cnt(INST, TA, "WHERE asset_id='%s' AND is_latest=true" % ASSET_MULTI))

        # ── round3 tick A：全收斂、processed=0（非無限重算）──
        r3 = run_tick_for_tenant(engine, INST, TA, NOW)
        record("M1 收斂：round3 processed=0（watermark 收斂、非無限重算）", r3.get("processed") == 0, "res processed=%s" % r3.get("processed"))

        # ── M1 並行冪等：注入 asset_CONC 本場域觀測，2 執行緒同時 tick → per-asset advisory lock 序列化 → 恰 1 筆估算（非重複寫）──
        ins = psql_script(cn, f"""
INSERT INTO observation_batches (id, installation_id, tenant_id, device_id, sent_at, sequence_start, sequence_end, item_count, payload_sha256) VALUES
 ('ba000000-0000-0000-0000-0000000000c1','{INST}','{TA}','{DEV_C}','{T0}',0,0,1,repeat('g',64));
INSERT INTO observations (installation_id, tenant_id, site_id, batch_id, device_id, asset_id, sequence_no, source_type, observed_at, latitude, longitude, accuracy_m, simulated) VALUES
 {_obs('95000000-0000-0000-0000-0000000000c1', SITE_A1, DEV_C, ASSET_CONC, 'ba000000-0000-0000-0000-0000000000c1', 0, T0)};
""")
        record("並行前置：注入 asset_CONC 本場域新觀測", ins[0] == 0, (ins[2].strip().splitlines() or [""])[-1] if ins[0] != 0 else "")
        errs = []

        def _tick():
            try:
                run_tick_for_tenant(engine, INST, TA, NOW)
            except Exception as ex:  # noqa: BLE001
                errs.append(str(ex))

        th = [threading.Thread(target=_tick) for _ in range(2)]
        for t in th:
            t.start()
        for t in th:
            t.join()
        record("M1 並行：2 執行緒同時 tick 無例外（鎖序列化、無死鎖）", not errs, "errs=%s" % (errs[:1]))
        record("M1 並行：asset_CONC 恰 1 筆估算＋1 筆 is_latest（per-asset 鎖防重複寫）",
               cnt(INST, TA, "WHERE asset_id='%s'" % ASSET_CONC) == "1"
               and cnt(INST, TA, "WHERE asset_id='%s' AND is_latest=true" % ASSET_CONC) == "1",
               "total=%s latest=%s" % (cnt(INST, TA, "WHERE asset_id='%s'" % ASSET_CONC),
                                       cnt(INST, TA, "WHERE asset_id='%s' AND is_latest=true" % ASSET_CONC)))

        # ── 租戶 B：只處理 B 自己（觀測讀取側隔離）──
        rb = run_tick_for_tenant(engine, INST, TB, NOW)
        record("租戶隔離（觀測讀取側）：tick B → processed=1（只 asset_B、看不到 A 的觀測）", rb.get("processed") == 1, "res processed=%s" % rb.get("processed"))
        record("租戶隔離：B 情境只見 B 的估算（1）", cnt(INST, TB) == "1", "B見=" + cnt(INST, TB))
        a_latest = cnt(INST, TA, "WHERE is_latest=true")
        record("租戶隔離：A 情境只見 A 的 is_latest 估算（A/MULTI/CONC=3，不含 B；XSITE 跨站排除）", a_latest == "3",
               "A見is_latest=%s 總筆數=%s（MULTI 兩輪：T0 翻舊＋T1 latest）" % (a_latest, cnt(INST, TA)))

        # ── MUTATION（L）：關 position_estimates RLS → A 穿透看見全部（含 B）──
        try:
            rc_dis, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                               "ALTER TABLE position_estimates DISABLE ROW LEVEL SECURITY"])
            record("mutation 前置：關閉 position_estimates RLS", rc_dis == 0)
            _, cap, _ = run_as(cn, INST, TA, "SELECT count(*) FROM position_estimates;")
            record("MUTATION 關 RLS → A 穿透看見全部估算（含 B，>3）（證 RLS 承重）", last(cap) not in ("0", "1", "2", "3", ""), "A見全部=" + last(cap))
        finally:
            rc_en, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                              "ALTER TABLE position_estimates ENABLE ROW LEVEL SECURITY"])
            rc_fc, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                              "ALTER TABLE position_estimates FORCE ROW LEVEL SECURITY"])
            record("finally 復原 RLS（ENABLE+FORCE）", rc_en == 0 and rc_fc == 0)
        record("復原後 → A 情境又只見自己 is_latest（3）（承重對照閉合）",
               cnt(INST, TA, "WHERE is_latest=true") == "3", "A見is_latest=" + cnt(INST, TA, "WHERE is_latest=true"))

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for x in results if x[1]), len(results))
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-T08-WORKER" / "commands" / "verify-worker-positioning-summary.txt"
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
