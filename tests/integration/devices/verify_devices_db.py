#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T05C devices／device_capabilities 層 RLS／複合 FK／情境承重 即時資料庫驗收（SQL 級）。

延續 T05 verify_assets_db.py 模式：固定 digest 容器、套 0001-0008、以 app_api 角色在交易內
SET LOCAL app.* 情境，證明 devices/capabilities 的紅線鏈：
  - 租戶隔離（A 看不到 B 的 device）＝RLS 承重；
  - 跨租戶引用拒絕（A 情境的 capability 指 B 的 device）＝複合 FK (tenant_id,device_id)→devices 擋 23503；
  - tenant 由情境決定、不採信 body：capability 的 tenant 寫成別租戶（FK 成立）→ RLS WITH CHECK 擋（承重）；
  - mutation：關掉 device_capabilities RLS → 原被擋的越權寫入穿透 → 證明 RLS 承重；finally 復原。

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

CTX_A = ("SET LOCAL app.installation_id = '%s'; SET LOCAL app.tenant_id = '%s';" % (INST, TA))
CTX_B = ("SET LOCAL app.installation_id = '%s'; SET LOCAL app.tenant_id = '%s';" % (INST, TB))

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


def insert_device(did, site_id, code, *, tenant_literal=None):
    tenant_expr = "'%s'" % tenant_literal if tenant_literal else "app.current_tenant()"
    return ("INSERT INTO devices (id, installation_id, tenant_id, site_id, device_code) "
            "VALUES ('%s', app.current_installation(), %s, '%s', '%s');"
            % (did, tenant_expr, site_id, code))


def insert_capability(device_id, cap, *, tenant_literal=None):
    tenant_expr = "'%s'" % tenant_literal if tenant_literal else "app.current_tenant()"
    return ("INSERT INTO device_capabilities (installation_id, tenant_id, device_id, capability_code, source) "
            "VALUES (app.current_installation(), %s, '%s', '%s', 'provisioning');"
            % (tenant_expr, device_id, cap))


def main():
    external = os.environ.get("LOC_DB_CONTAINER")
    own = external is None
    cn = external or ("loc-t05c-devices-db-%d" % int(time.time()))
    if own:
        rc, _, err = sh(["docker", "run", "-d", "--name", cn,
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
            rc, _, err = psql_script(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                record("migration 套用 " + f.name, False, (err.strip().splitlines() or ["rc=%d" % rc])[-1])
                return 1
        record("migration 0001-0008 乾淨套用", True, "%d 檔" % len(files))

        rc, _, err = psql_script(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES
 ('{TA}','{INST}','tenantA','A'),('{TB}','{INST}','tenantB','B');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A1}','{INST}','{TA}','siteA1','Site A1'),
 ('{SITE_B1}','{INST}','{TB}','siteB1','Site B1');
""")
        record("seed 兩租戶兩站點", rc == 0, (err.strip().splitlines() or [""])[-1] if rc != 0 else "")

        # ALLOW：A/B 情境各建自己的 device（tenant 取 app.current_tenant()）。
        rc, _, err = run_as_api(cn, CTX_A, insert_device(DEV_A, SITE_A1, "SN-A"))
        record("ALLOW A 情境建 device（tenant 由 app.current_tenant 寫入）→ 成功",
               rc == 0, (err.strip().splitlines() or [""])[-1] if rc != 0 else "")
        _, who, _ = run_as_api(cn, CTX_A, "SELECT tenant_id FROM devices WHERE id='%s';" % DEV_A)
        record("tenant 由情境決定：新 device.tenant_id = A（非 body）", last(who) == TA, "tenant=" + last(who))
        rc, _, err = run_as_api(cn, CTX_B, insert_device(DEV_B, SITE_B1, "SN-B"))
        record("ALLOW B 情境建自己 device → 成功", rc == 0,
               (err.strip().splitlines() or [""])[-1] if rc != 0 else "")

        # ISOLATION：A 只見自己的 device（1），看不到 B 的。
        _, ca, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM devices;")
        record("ISOLATION A 情境只見 1 列（自己）", last(ca) == "1", "A count=" + last(ca))
        _, cab, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM devices WHERE id='%s';" % DEV_B)
        record("ISOLATION A 看不到 B 的 device（0）", last(cab) == "0", "A見B=" + last(cab))

        # ALLOW capability：A 情境為 DEV_A 寫能力列（同租戶）→ 成功。
        rc, _, err = run_as_api(cn, CTX_A, insert_capability(DEV_A, "input.sos_button"))
        record("ALLOW A 情境為自己 device 寫 capability → 成功", rc == 0,
               (err.strip().splitlines() or [""])[-1] if rc != 0 else "")

        # DENY 跨租戶引用：A 情境（tenant=A）的 capability 指 B 的 device → 複合 FK (tenant_id,device_id) 無 (A,DEV_B) → 擋。
        #   以 DO 區塊捕捉 SQLSTATE，直接斷言 23503（不只比對文字；foreign_key_violation 的碼即 23503）。
        fk_do = ("DO $$ BEGIN %s "
                 "RAISE EXCEPTION 'NO_FK_ERROR'; "
                 "EXCEPTION WHEN foreign_key_violation THEN RAISE NOTICE 'GOTSQLSTATE=%%', SQLSTATE; END $$;"
                 % insert_capability(DEV_B, "evil.cap"))
        _, _, err = run_as_api(cn, CTX_A, fk_do)
        record("DENY A 的 capability 指 B 的 device → 複合 FK (tenant_id,device_id) 承重＝SQLSTATE 23503",
               "GOTSQLSTATE=23503" in err, (err.strip().splitlines() or [""])[-1][-80:])

        # 不採信 body（RLS 開）：A 情境但把 capability 的 tenant 寫成 B、device 用 B 自己的 DEV_B（FK 成立）
        #   → RLS WITH CHECK（tenant_id=B ≠ current_tenant()=A）擋下。
        spoof = insert_capability(DEV_B, "spoof.cap", tenant_literal=TB)
        rc, _, err = run_as_api(cn, CTX_A, spoof)
        is_rls = "row-level security" in err
        record("DENY A 情境把 capability.tenant 寫成 B（惡意 body、FK 成立）→ RLS WITH CHECK 擋（不採信 body、承重）",
               rc != 0 and is_rls, "rc=%d err=%s" % (rc, (err.strip().splitlines() or [""])[-1][-70:]))

        # DENY 無情境：不 SET app.* → current_*()=NULL → fail-closed。
        rc, _, err = run_as_api(cn, "", insert_capability(DEV_A, "noctx.cap"))
        record("DENY 無情境寫 capability → fail-closed（擋下）", rc != 0,
               "rc=%d err=%s" % (rc, (err.strip().splitlines() or [""])[-1][-70:]))

        # MUTATION（成對承重）：關 device_capabilities RLS → 同型越權穿透 → finally 復原（ENABLE+FORCE）。
        try:
            rc_dis, _, e_dis = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                                   "ALTER TABLE device_capabilities DISABLE ROW LEVEL SECURITY"])
            record("mutation 前置：關閉 device_capabilities RLS 成功", rc_dis == 0,
                   (e_dis.strip().splitlines() or [""])[-1] if rc_dis != 0 else "")
            rc, _, err = run_as_api(cn, CTX_A, insert_capability(DEV_B, "spoof.mut", tenant_literal=TB))
            record("MUTATION 關閉 RLS → 同型 tenant=B 越權寫入穿透（證明 RLS 承重）",
                   rc == 0, "rc=%d err=%s" % (rc, (err.strip().splitlines() or [""])[-1][-70:] if rc != 0 else "穿透"))
        finally:
            rc_en, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                              "ALTER TABLE device_capabilities ENABLE ROW LEVEL SECURITY"])
            rc_fc, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                              "ALTER TABLE device_capabilities FORCE ROW LEVEL SECURITY"])
            record("finally 復原 RLS（ENABLE+FORCE）回傳碼皆 0（容器不殘留關閉狀態）",
                   rc_en == 0 and rc_fc == 0, "enable_rc=%d force_rc=%d" % (rc_en, rc_fc))

        # 復原後：同型 spoof 又被 RLS 擋下（承重對照閉合）。
        rc, _, err = run_as_api(cn, CTX_A, insert_capability(DEV_B, "spoof.restore", tenant_literal=TB))
        record("復原 RLS 後 → 同型 spoof 又被擋（承重對照閉合）",
               rc != 0 and "row-level security" in err,
               "rc=%d err=%s" % (rc, (err.strip().splitlines() or [""])[-1][-70:]))

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for r in results if r[1]), len(results))
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-T05C" / "commands" / "verify-devices-db-summary.txt"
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
        if own:
            sh(["docker", "rm", "-f", cn])


if __name__ == "__main__":
    sys.exit(main())
