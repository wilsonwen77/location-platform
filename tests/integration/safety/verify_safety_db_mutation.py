#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T09B DB 承重 mutation + 中性對照（L 級；對齊 FOUR-TIER §0 硬規矩）。

固定 digest 容器、套全部 migration、seed、建第一筆未結事件（key=K）。
  前置核對：第一筆未結事件確實存在（count=1），否則整段作廢。
  中性對照（benign）：COMMENT ON TABLE safety_events（不改行為）→ open-dedupe 仍擋重複（23505）→ 應「存活」。
  真 mutant：DROP INDEX safety_events_open_dedupe → 重複未結事件不再被擋（無 23505）→ 應「被抓」。
若中性對照未存活或真 mutant 未被抓 → 整段作廢判紅。退出碼：全符合=0；否則非零。
"""
import subprocess
import sys
import time
from pathlib import Path

for _s in ("stdout", "stderr"):
    try:
        getattr(sys, _s).reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

MIG_DIR = Path(__file__).resolve().parents[3] / "infra" / "migrations"
PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"
INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
SITE_A1 = "50000000-0000-0000-0000-0000000000a1"
DEV_A = "d9000000-0000-0000-0000-0000000000a1"
CTX_A = "SET LOCAL app.installation_id = '%s'; SET LOCAL app.tenant_id = '%s';" % (INST, TA)
results = []


def record(name, ok, detail=""):
    results.append((name, ok))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (" :: " + detail) if detail else ""), flush=True)


def sh(args, data=None, timeout=120):
    r = subprocess.run(args, input=data, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode, (r.stdout or ""), (r.stderr or "")


def psql(cn, body):
    return sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-v", "ON_ERROR_STOP=1", "-f", "-"], data=body)


def run_as_api(cn, tail):
    full = "SET ROLE app_api; BEGIN; %s %s COMMIT;" % (CTX_A, tail)
    return sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-q", "-v", "ON_ERROR_STOP=1", "-tAc", full])


INS = ("INSERT INTO safety_events (id,installation_id,tenant_id,device_id,event_type,trigger_source,severity,"
       "dedupe_key,first_detected_at,last_detected_at,rule_version) VALUES "
       "(gen_random_uuid(),app.current_installation(),app.current_tenant(),'%s','sos','app_button','critical',"
       "'K',now(),now(),'rv1');" % DEV_A)


def dup_sqlstate(cn):
    """插入同 (tenant,sos,K) 第二筆未結，回 SQLSTATE（INSERT 成功→""；被約束擋→其 SQLSTATE；
    基礎設施/連線失敗且無任何標記→"INFRA"，使中性對照與 mutant 判定皆 fail-closed（依賴壞掉→轉紅）。"""
    do = ("DO $$ BEGIN %s RAISE NOTICE 'GOTSQLSTATE=OK'; EXCEPTION WHEN OTHERS THEN RAISE NOTICE 'GOTSQLSTATE=%%', SQLSTATE; END $$;" % INS)
    rc, _, err = run_as_api(cn, do)
    # fail-closed：非零 rc＝基礎設施/連線/COMMIT 失敗，一律 INFRA；即使 err 殘留舊的
    # GOTSQLSTATE=OK NOTICE 也不得判成「INSERT 成功（mutant 被抓）」（修 Codex R3-M1）。
    if rc != 0:
        return "INFRA(rc=%d)" % rc
    for ln in err.splitlines():
        if "GOTSQLSTATE=" in ln:
            code = ln.split("GOTSQLSTATE=")[1].strip()
            return "" if code == "OK" else code
    # rc==0 卻無任何 GOTSQLSTATE 標記＝非預期輸出，亦 fail-closed（不靜默回 ""）。
    return "INFRA(no-marker)"


def main():
    cn = "loc-t09b-mut-%d" % int(time.time())
    rc, _, err = sh(["docker", "run", "-d", "--name", cn, "-e", "POSTGRES_USER=%s" % PGUSER,
                     "-e", "POSTGRES_PASSWORD=%s" % PGPW, "-e", "POSTGRES_DB=%s" % PGDB, IMAGE])
    if rc != 0:
        print("INFRA-FAIL: " + err.strip(), file=sys.stderr)
        return 2
    try:
        for _ in range(60):
            rc, out, _ = sh(["docker", "exec", cn, "psql", "postgresql://%s:%s@127.0.0.1:5432/%s" % (PGUSER, PGPW, PGDB), "-tAc", "SELECT 1"])
            if rc == 0 and out.strip() == "1":
                break
            time.sleep(1)
        for f in sorted(MIG_DIR.glob("0*.sql")):
            rc, _, e = psql(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                print("migration fail %s: %s" % (f.name, e), file=sys.stderr)
                return 1
        rc, _, e = psql(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','i','I');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES ('{TA}','{INST}','tA','A');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES ('{SITE_A1}','{INST}','{TA}','s','S');
INSERT INTO devices (id, installation_id, tenant_id, site_id, device_code) VALUES ('{DEV_A}','{INST}','{TA}','{SITE_A1}','SN');
""")
        if rc != 0:
            print("seed fail: " + e, file=sys.stderr)
            return 1
        # 建第一筆未結事件（key=K）。
        rc, _, e = run_as_api(cn, INS)
        if rc != 0:
            print("first-event insert fail: " + e, file=sys.stderr)
            return 1
        _, cnt, _ = run_as_api(cn, "SELECT count(*) FROM safety_events WHERE dedupe_key='K' AND status='open';")
        cnt = (cnt.strip().splitlines() or [""])[-1]
        record("前置：第一筆未結事件存在（count=1）", cnt == "1", "count=" + cnt)

        # 中性對照：benign COMMENT（不改行為）→ 去重仍應擋（23505、存活）。前置 DDL 須成功（fail-closed）。
        rc, _, e = psql(cn, "COMMENT ON TABLE safety_events IS 'neutral-control';")
        record("前置：benign COMMENT 套用成功", rc == 0, (e.strip().splitlines() or [""])[-1][:60] if rc != 0 else "")
        neutral = dup_sqlstate(cn)
        record("中性對照：benign COMMENT 後 open-dedupe 仍擋重複（23505，存活）", neutral == "23505", "SQLSTATE=" + (neutral or "<none>"))

        # 真 mutant：DROP open-dedupe 唯一索引 → 重複不再被擋（INSERT 成功→""）→ 被抓。前置 DDL 須成功。
        rc, _, e = psql(cn, "DROP INDEX safety_events_open_dedupe;")
        record("前置：DROP open-dedupe 索引成功", rc == 0, (e.strip().splitlines() or [""])[-1][:60] if rc != 0 else "")
        mutated = dup_sqlstate(cn)
        record("真 mutant：DROP open-dedupe 索引 → 重複未結不再被擋（guard 承重）", mutated == "", "SQLSTATE=" + (mutated or "<none>"))

        ok = all(o for _, o in results)
        if neutral != "23505":
            print("中性對照未存活 → 整段結果作廢並判紅", flush=True)
            ok = False
        print("\n==== mutation 總結 %d/%d PASS（前置＋中性存活＋mutant 被抓）====" % (sum(1 for _, o in results if o), len(results)), flush=True)
        return 0 if ok else 1
    finally:
        sh(["docker", "rm", "-f", cn])


if __name__ == "__main__":
    sys.exit(main())
