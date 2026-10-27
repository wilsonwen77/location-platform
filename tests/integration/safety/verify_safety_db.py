#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T09B（DB 層承重 slice 1/3）：safety_events／safety_event_evidence 真庫承重（SQL 級）。

延續 verify_observations_db.py 模式：固定 digest 容器、套完整 0001-00NN（排除任一即 dependency FAIL）、app_api 情境、
直接斷言 SQLSTATE／affected rows（不只看非零 exit，避免「因表不存在而假綠」）。
承重（對齊 0005_safety.sql／05 §6-§7）：
  safety_events：
    - status/event_type/severity/trigger_source CHECK（23514）、engineering_score/aggregate_version CHECK（23514）；
    - open-dedupe partial 唯一：open/acknowledged/in_progress 三態皆擋同 (tenant,event_type,dedupe)（23505），cancelled/resolved 放行；
    - aggregate_version 樂觀鎖 CAS（UPDATE ... WHERE aggregate_version=expected → 版本不符 0 列）；
    - 複合 FK (tenant,device)/(tenant,asset)/(tenant,rule_profile) 23503；RLS 隔離、不採信 body(WITH CHECK 42501)、無情境 fail-closed(42501)。
  safety_event_evidence：複合 FK (tenant,event) 23503、跨租戶隔離；append-only：app_api 無 UPDATE/DELETE 權(42501)＋owner 經 forbid_mutation trigger(0A000)。
  mutation（另見 verify_safety_db_mutation.py）：移除具名約束→對應斷言翻紅＋中性對照存活。
退出碼：全 PASS=0；任一 FAIL 或基礎設施問題=非零。
LOC_MIG_EXCLUDE=0005_safety.sql 可產生「置入前」可重現 red。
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
ASSET_B = "a9000000-0000-0000-0000-0000000000b1"
PROF_A = "c8000000-0000-0000-0000-0000000000a1"
PROF_B = "c8000000-0000-0000-0000-0000000000b1"
EVT_A = "f9000000-0000-0000-0000-0000000000a1"
EVT_A3 = "f9000000-0000-0000-0000-0000000000a3"
EVID1 = "e9000000-0000-0000-0000-0000000000e1"
ACTOR = "c9000000-0000-0000-0000-0000000000a1"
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


def sqlstate_of(err):
    for ln in err.splitlines():
        if "GOTSQLSTATE=" in ln:
            return ln.split("GOTSQLSTATE=")[1].strip()
    return ""


def deny(cn, ctx, tail, expect, name):
    """以 app_api 情境跑；斷言擲出之 SQLSTATE 精確等於 expect（非只看非零 exit）。"""
    do = ("DO $$ BEGIN %s RAISE EXCEPTION 'NO_ERROR'; "
          "EXCEPTION WHEN OTHERS THEN RAISE NOTICE 'GOTSQLSTATE=%%', SQLSTATE; END $$;" % tail)
    _, _, err = run_as_api(cn, ctx, do)
    got = sqlstate_of(err)
    record(name, got == expect, "SQLSTATE=" + got)


def deny_super(cn, tail, expect, name):
    """以 superuser（繞 RLS、持所有權限）跑；用於承重 trigger（owner 也擋）。"""
    do = ("DO $$ BEGIN %s RAISE EXCEPTION 'NO_ERROR'; "
          "EXCEPTION WHEN OTHERS THEN RAISE NOTICE 'GOTSQLSTATE=%%', SQLSTATE; END $$;" % tail)
    _, _, err = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-q",
                    "-v", "ON_ERROR_STOP=1", "-tAc", "BEGIN; %s COMMIT;" % do])
    got = sqlstate_of(err)
    record(name, got == expect, "SQLSTATE=" + got)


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


def ins_event(eid, device_id, *, event_type="sos", trigger="app_button", severity="critical",
              status=None, dedupe="k", tenant_literal=None, asset_id=None, rule_profile_id=None,
              engineering_score=None, aggregate_version=None):
    te = "'%s'" % tenant_literal if tenant_literal else "app.current_tenant()"
    cols = ["id", "installation_id", "tenant_id", "device_id", "event_type", "trigger_source",
            "severity", "dedupe_key", "first_detected_at", "last_detected_at", "rule_version"]
    vals = ["'%s'" % eid, "app.current_installation()", te, "'%s'" % device_id, "'%s'" % event_type,
            "'%s'" % trigger, "'%s'" % severity, "'%s'" % dedupe, "now()", "now()", "'rv1'"]
    if status:
        cols.append("status"); vals.append("'%s'" % status)
    if asset_id:
        cols.append("asset_id"); vals.append("'%s'" % asset_id)
    if rule_profile_id:
        cols.append("rule_profile_id"); vals.append("'%s'" % rule_profile_id)
    if engineering_score is not None:
        cols.append("engineering_score"); vals.append(str(engineering_score))
    if aggregate_version is not None:
        cols.append("aggregate_version"); vals.append(str(aggregate_version))
    return "INSERT INTO safety_events (%s) VALUES (%s);" % (", ".join(cols), ", ".join(vals))


def ins_evidence(event_id, evid, *, evidence_type="reading", role="supporting", tenant_literal=None):
    te = "'%s'" % tenant_literal if tenant_literal else "app.current_tenant()"
    return ("INSERT INTO safety_event_evidence "
            "(installation_id, tenant_id, event_id, evidence_type, evidence_id, role, summary_hash) "
            "VALUES (app.current_installation(), %s, '%s', '%s', '%s', '%s', '%s');"
            % (te, event_id, evidence_type, evid, role, H64))


def cas(cn, ctx, set_cols, eid, expect_ver):
    _, out, _ = run_as_api(cn, ctx,
        "WITH u AS (UPDATE safety_events SET %s, aggregate_version=aggregate_version+1 "
        "WHERE id='%s' AND aggregate_version=%d RETURNING 1) SELECT count(*) FROM u;"
        % (set_cols, eid, expect_ver))
    return last(out)


def main():
    external = os.environ.get("LOC_DB_CONTAINER")
    own = external is None
    cn = external or ("loc-t09b-safety-db-%d" % int(time.time()))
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

        # dependency 承重：必須完整套用全部 migration；排除任一 → FAIL（修 R1 M3）。
        full = [f.name for f in sorted(MIG_DIR.glob("0*.sql"))]
        excl = set(x.strip() for x in os.environ.get("LOC_MIG_EXCLUDE", "").split(",") if x.strip())
        files = [f for f in sorted(MIG_DIR.glob("0*.sql")) if f.name not in excl]
        applied = [f.name for f in files]
        if applied != full:
            record("dependency：完整套用全部 migration（無排除）", False, "缺=%s" % sorted(excl))
            # 仍嘗試套用現有檔以產生後續 red（表缺→斷言翻紅）。
        else:
            record("dependency：完整套用全部 migration（%d 檔、無排除）" % len(full), True)
        for f in files:
            rc, _, e = psql_script(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                record("migration 套用 " + f.name, False, (e.strip().splitlines() or ["rc=%d" % rc])[-1])
                return 1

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
 ('{ASSET_B}','{INST}','{TB}','person','assetB','Asset B','{SITE_B1}');
INSERT INTO safety_rule_profiles (id, installation_id, tenant_id, profile_code, version, scope_type, rules, content_hash) VALUES
 ('{PROF_A}','{INST}','{TA}','pA',1,'tenant','{{}}','{H64}'),('{PROF_B}','{INST}','{TB}','pB',1,'tenant','{{}}','{H64}');
""")
        record("seed 兩租戶 sites/devices/assets/profiles", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        # ALLOW A 建 open 事件（帶合法 asset/profile）。
        rc, _, e = run_as_api(cn, CTX_A, ins_event(EVT_A, DEV_A, dedupe="sos|A", asset_id=ASSET_A, rule_profile_id=PROF_A))
        record("ALLOW A 建 safety_event(open,asset,profile) → 成功", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")
        _, sv, _ = run_as_api(cn, CTX_A, "SELECT status||'/'||aggregate_version FROM safety_events WHERE id='%s';" % EVT_A)
        record("預設 status=open/aggregate_version=1", last(sv) == "open/1", "got=" + last(sv))

        # open-dedupe partial 三態皆擋（修 R1 M2）。
        deny(cn, CTX_A, ins_event("f9000000-0000-0000-0000-0000000000d1", DEV_A, dedupe="sos|A"), "23505",
             "DENY dedupe 第二筆（現 open）→ 23505")
        cas(cn, CTX_A, "status='acknowledged', acknowledged_by='%s', acknowledged_at=now()" % ACTOR, EVT_A, 1)
        deny(cn, CTX_A, ins_event("f9000000-0000-0000-0000-0000000000d2", DEV_A, dedupe="sos|A"), "23505",
             "DENY dedupe（現 acknowledged）→ 23505")
        cas(cn, CTX_A, "status='in_progress'", EVT_A, 2)
        deny(cn, CTX_A, ins_event("f9000000-0000-0000-0000-0000000000d3", DEV_A, dedupe="sos|A"), "23505",
             "DENY dedupe（現 in_progress）→ 23505")

        # 樂觀鎖 CAS：命中 1 列；版本不符 0 列。
        r1 = cas(cn, CTX_A, "status='resolved', resolution_code='h', resolution_note='n'", EVT_A, 3)
        record("樂觀鎖 CAS：WHERE version=3 命中 1 列（轉 resolved）", r1 == "1", "rows=" + r1)
        r0 = cas(cn, CTX_A, "status='cancelled'", EVT_A, 3)
        record("樂觀鎖 CAS：版本不符（WHERE version=3、現為 4）命中 0 列", r0 == "0", "rows=" + r0)

        # 結案(resolved)後同 key 可再開（partial 不含 resolved）。
        rc, _, e = run_as_api(cn, CTX_A, ins_event(EVT_A3, DEV_A, dedupe="sos|A", asset_id=ASSET_A))
        record("resolved 後同 key 可再開一筆 open → 成功", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")
        # cancelled 後亦可再開（另一 key 驗 cancelled 不佔 partial）。
        # 前態須可靠成立並被計數斷言（修 R3 M2：原前置兩步未驗 rc/rowcount，換成空操作仍假綠）。
        rc, _, e = run_as_api(cn, CTX_A, ins_event("f9000000-0000-0000-0000-0000000000c9", DEV_A, dedupe="cx|A"))
        record("前置：建 cx|A open 事件 → 成功", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")
        _, cxu, _ = run_as_api(cn, CTX_A,
            "WITH u AS (UPDATE safety_events SET status='cancelled', aggregate_version=aggregate_version+1, "
            "cancel_source='s', cancel_reason='r' WHERE dedupe_key='cx|A' AND status='open' RETURNING 1) "
            "SELECT count(*) FROM u;")
        record("前置：cx|A open→cancelled 命中 1 列", last(cxu) == "1", "rows=" + last(cxu))
        _, cxc, _ = run_as_api(cn, CTX_A,
            "SELECT count(*) FROM safety_events WHERE dedupe_key='cx|A' AND status='cancelled';")
        record("前置：cx|A 確為 cancelled 前態（count=1）", last(cxc) == "1", "count=" + last(cxc))
        rc, _, e = run_as_api(cn, CTX_A, ins_event("f9000000-0000-0000-0000-0000000000ca", DEV_A, dedupe="cx|A"))
        record("cancelled 後同 key 可再開 → 成功", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        # CHECK 列舉／數值（修 R1 M4）。
        deny(cn, CTX_A, ins_event("f9000000-0000-0000-0000-0000000000e1", DEV_A, status="bogus", dedupe="k1"), "23514",
             "DENY status 非列舉 → 23514")
        deny(cn, CTX_A, ins_event("f9000000-0000-0000-0000-0000000000e2", DEV_A, event_type="boom", dedupe="k2"), "23514",
             "DENY event_type 非列舉 → 23514")
        deny(cn, CTX_A, ins_event("f9000000-0000-0000-0000-0000000000e3", DEV_A, severity="meh", dedupe="k3"), "23514",
             "DENY severity 非列舉 → 23514")
        deny(cn, CTX_A, ins_event("f9000000-0000-0000-0000-0000000000e4", DEV_A, trigger="telepathy", dedupe="k4"), "23514",
             "DENY trigger_source 非列舉 → 23514")
        deny(cn, CTX_A, ins_event("f9000000-0000-0000-0000-0000000000e5", DEV_A, engineering_score=101, dedupe="k5"), "23514",
             "DENY engineering_score>100 → 23514")
        deny(cn, CTX_A, ins_event("f9000000-0000-0000-0000-0000000000e6", DEV_A, aggregate_version=0, dedupe="k6"), "23514",
             "DENY aggregate_version<1 → 23514")

        # 複合 FK（修 R1 M4）。
        deny(cn, CTX_A, ins_event("f9000000-0000-0000-0000-0000000000f1", DEV_B, dedupe="k7"), "23503",
             "DENY A 事件指 B device → 複合 FK (tenant,device) 23503")
        deny(cn, CTX_A, ins_event("f9000000-0000-0000-0000-0000000000f2", DEV_A, asset_id=ASSET_B, dedupe="k8"), "23503",
             "DENY A 事件指 B asset → 複合 FK (tenant,asset) 23503")
        deny(cn, CTX_A, ins_event("f9000000-0000-0000-0000-0000000000f3", DEV_A, rule_profile_id=PROF_B, dedupe="k9"), "23503",
             "DENY A 事件指 B rule_profile → 複合 FK (tenant,rule_profile) 23503")

        # 不採信 body（WITH CHECK 42501）、無情境 fail-closed（修 R1 M1：斷言精確 SQLSTATE）。
        deny(cn, CTX_A, ins_event("f9000000-0000-0000-0000-0000000000f4", DEV_B, dedupe="k10", tenant_literal=TB), "42501",
             "DENY A 情境把 tenant 寫成 B → RLS WITH CHECK 42501（不採信 body）")
        deny(cn, "", ins_event("f9000000-0000-0000-0000-0000000000f5", DEV_A, dedupe="k11"), "42501",
             "DENY 無情境建事件 → fail-closed 42501")

        # ISOLATION：B 看不到 A。
        run_as_api(cn, CTX_B, ins_event("f9000000-0000-0000-0000-0000000000b1", DEV_B, dedupe="sos|B"))
        _, cbo, _ = run_as_api(cn, CTX_B, "SELECT count(*) FROM safety_events WHERE tenant_id='%s';" % TA)
        record("ISOLATION B 看不到 A 的事件（0）", last(cbo) == "0", "B見A=" + last(cbo))

        # evidence 複合 FK／跨租戶／append-only（修 R1 M1/M4）。
        rc, _, e = run_as_api(cn, CTX_A, ins_evidence(EVT_A3, EVID1))
        record("ALLOW A 建 evidence → 成功", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")
        deny(cn, CTX_A, ins_evidence("f9000000-0000-0000-0000-00000000dead", "e9000000-0000-0000-0000-0000000000e2"), "23503",
             "DENY evidence 指不存在 event → 複合 FK (tenant,event) 23503")
        deny(cn, CTX_B, ins_evidence(EVT_A3, "e9000000-0000-0000-0000-0000000000e3"), "23503",
             "DENY B 為 A 的 event 建 evidence → 跨租戶 FK/RLS 擋 23503")
        deny(cn, CTX_A, "UPDATE safety_event_evidence SET role='contradicting' WHERE event_id='%s';" % EVT_A3, "42501",
             "DENY evidence app_api UPDATE → 無權 42501")
        deny(cn, CTX_A, "DELETE FROM safety_event_evidence WHERE event_id='%s';" % EVT_A3, "42501",
             "DENY evidence app_api DELETE → 無權 42501")
        deny_super(cn, "UPDATE safety_event_evidence SET role='contradicting' WHERE event_id='%s';" % EVT_A3, "0A000",
                   "DENY evidence owner UPDATE → append-only trigger 0A000")
        deny_super(cn, "DELETE FROM safety_event_evidence WHERE event_id='%s';" % EVT_A3, "0A000",
                   "DENY evidence owner DELETE → append-only trigger 0A000")

        # MUTATION：關 safety_events RLS → A 穿透見 B → 復原 FORCE 又擋。
        _, abv, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM safety_events WHERE tenant_id='%s';" % TB)
        record("RLS：A 看不到 B 的事件（0）", last(abv) == "0", "A見B=" + last(abv))
        try:
            rc_d, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                             "ALTER TABLE safety_events DISABLE ROW LEVEL SECURITY"])
            record("mutation 前置：關 safety_events RLS", rc_d == 0)
            _, ap, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM safety_events WHERE tenant_id='%s';" % TB)
            record("MUTATION 關 RLS → A 穿透見 B（>=1）", last(ap) not in ("0", ""), "A見B=" + last(ap))
        finally:
            sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                "ALTER TABLE safety_events ENABLE ROW LEVEL SECURITY"])
            rc_f, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                             "ALTER TABLE safety_events FORCE ROW LEVEL SECURITY"])
            record("finally 復原 safety_events RLS（FORCE）", rc_f == 0)
        _, ap2, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM safety_events WHERE tenant_id='%s';" % TB)
        record("復原後 → A 又看不到 B（0）（承重閉合）", last(ap2) == "0", "A見B=" + last(ap2))

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for r in results if r[1]), len(results))
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-T09B" / "commands" / "verify-safety-db-summary.txt"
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
