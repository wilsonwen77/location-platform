#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T06A device_identifiers／asset_device_bindings 層 schema／RLS／複合 FK／字典約束 即時資料庫承重（SQL 級）。

延續 T05 verify_devices_db.py 模式：固定 digest 容器、套 0001-0009、以 app_api 角色在交易內
SET LOCAL app.* 情境，直接斷言 SQLSTATE，證明綁定地基的紅線鏈：
  識別碼（§4.3）：
    - 跨租戶 identifier→device 複合 FK (tenant_id,device_id) 擋 → 23503；
    - 同 device+type 有效期重疊 → EXCLUDE 擋 → 23P01；
    - 查找唯一 (tenant,type,hash,valid_from) 重複 → 23505（跨 device 也擋，避免同一識別碼同時綁兩機）；
    - identifier_type 非列舉 / valid_until ≤ valid_from → 23514。
  綁定（§4.4）：
    - 跨租戶 asset/device/bound_by 複合 FK → 23503；
    - 同 device 有效 primary_tag 僅一筆（partial unique）→ 23505；
    - binding_role / bind_method 非列舉 → 23514；
    - 解綁＝填 valid_until（UPDATE，不刪）後，同 device 可再建有效 primary_tag（partial unique 釋放）；
  共通：
    - 租戶隔離（A 看不到 B）＝RLS；tenant 不採信 body（寫成 B 情境 A → RLS WITH CHECK 擋）；無情境 fail-closed；
    - mutation：關 asset_device_bindings RLS → 越權穿透 → finally 復原（成對承重）。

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
DEV_A2 = "d6000000-0000-0000-0000-0000000000a2"
DEV_B = "d6000000-0000-0000-0000-0000000000b1"
ASSET_A = "a7000000-0000-0000-0000-0000000000a1"
ASSET_B = "a7000000-0000-0000-0000-0000000000b1"
PRIN_A = "90000000-0000-0000-0000-0000000000a1"
PRIN_B = "90000000-0000-0000-0000-0000000000b1"

H1 = "aabbccddeeff00112233445566778899aabbccddeeff00112233445566778899"
H2 = "99887766554433221100ffeeddccbbaa99887766554433221100ffeeddccbbaa"
VF1 = "2026-01-01 00:00:00+08"
VF2 = "2026-06-01 00:00:00+08"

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


def ins_identifier(device_id, itype, hexhash, *, vf=VF1, vu="NULL", suffix="1234", tenant_literal=None):
    te = "'%s'" % tenant_literal if tenant_literal else "app.current_tenant()"
    vu_expr = "NULL" if vu == "NULL" else "'%s'" % vu
    return ("INSERT INTO device_identifiers "
            "(installation_id, tenant_id, device_id, identifier_type, normalized_value_hash, display_suffix, valid_from, valid_until) "
            "VALUES (app.current_installation(), %s, '%s', '%s', decode('%s','hex'), '%s', '%s', %s);"
            % (te, device_id, itype, hexhash, suffix, vf, vu_expr))


def ins_binding(asset_id, device_id, role, bound_by, *, method="manual", vf=VF1, vu="NULL", tenant_literal=None):
    te = "'%s'" % tenant_literal if tenant_literal else "app.current_tenant()"
    vu_expr = "NULL" if vu == "NULL" else "'%s'" % vu
    return ("INSERT INTO asset_device_bindings "
            "(installation_id, tenant_id, asset_id, device_id, binding_role, valid_from, valid_until, bound_by, bind_method, verification) "
            "VALUES (app.current_installation(), %s, '%s', '%s', '%s', '%s', %s, '%s', '%s', '{}'::jsonb);"
            % (te, asset_id, device_id, role, vf, vu_expr, bound_by, method))


def deny(cn, ctx, tail, expect_code, name):
    """以 DO 區塊包住應失敗的寫入：成功→RAISE（P0001）；失敗→捕捉並 RAISE NOTICE 'GOTSQLSTATE=<碼>'。"""
    do = ("DO $$ BEGIN %s RAISE EXCEPTION 'NO_ERROR_EXPECTED_%s'; "
          "EXCEPTION WHEN OTHERS THEN RAISE NOTICE 'GOTSQLSTATE=%%', SQLSTATE; END $$;" % (tail, expect_code))
    _, _, err = run_as_api(cn, ctx, do)
    record(name, ("GOTSQLSTATE=" + expect_code) in err, (err.strip().splitlines() or [""])[-1][-90:])


def main():
    external = os.environ.get("LOC_DB_CONTAINER")
    own = external is None
    cn = external or ("loc-t06a-bindings-db-%d" % int(time.time()))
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

        # LOC_MIG_EXCLUDE：逗號分隔的 migration 檔名，套用時略過（供「置入某 migration 前」的 true-red 可重現重跑）。
        _excl = set(x.strip() for x in os.environ.get("LOC_MIG_EXCLUDE", "").split(",") if x.strip())
        files = [f for f in sorted(MIG_DIR.glob("0*.sql")) if f.name not in _excl]
        for f in files:
            rc, _, err = psql_script(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                record("migration 套用 " + f.name, False, (err.strip().splitlines() or ["rc=%d" % rc])[-1])
                return 1
        record("migration 0001-0009 乾淨套用", True, "%d 檔" % len(files))

        # seed（superuser bypass RLS，顯式 tenant 字面）：install/tenants/sites/principals/assets/devices。
        rc, _, err = psql_script(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES
 ('{TA}','{INST}','tenantA','A'),('{TB}','{INST}','tenantB','B');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A1}','{INST}','{TA}','siteA1','Site A1'),
 ('{SITE_B1}','{INST}','{TB}','siteB1','Site B1');
INSERT INTO principals (id, installation_id, tenant_id, subject) VALUES
 ('{PRIN_A}','{INST}','{TA}','subA'),('{PRIN_B}','{INST}','{TB}','subB');
INSERT INTO assets (id, installation_id, tenant_id, site_id, asset_code, name, asset_type) VALUES
 ('{ASSET_A}','{INST}','{TA}','{SITE_A1}','AST-A','Asset A','equipment'),
 ('{ASSET_B}','{INST}','{TB}','{SITE_B1}','AST-B','Asset B','equipment');
INSERT INTO devices (id, installation_id, tenant_id, site_id, device_code) VALUES
 ('{DEV_A}','{INST}','{TA}','{SITE_A1}','SN-A'),
 ('{DEV_A2}','{INST}','{TA}','{SITE_A1}','SN-A2'),
 ('{DEV_B}','{INST}','{TB}','{SITE_B1}','SN-B');
""")
        record("seed 兩租戶（sites/principals/assets/devices）", rc == 0, (err.strip().splitlines() or [""])[-1] if rc != 0 else "")

        # ── device_identifiers ───────────────────────────────────
        # ALLOW：A 情境為 DEV_A 建 ble_mac 識別碼（tenant 由情境）。
        rc, _, err = run_as_api(cn, CTX_A, ins_identifier(DEV_A, "ble_mac", H1, vf=VF1))
        record("ALLOW A 建 DEV_A ble_mac 識別碼 → 成功", rc == 0, (err.strip().splitlines() or [""])[-1] if rc != 0 else "")

        # ISOLATION：A 見 1、B 見 0。
        _, ca, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM device_identifiers;")
        record("ISOLATION A 情境只見自己的識別碼（1）", last(ca) == "1", "A count=" + last(ca))
        _, cb, _ = run_as_api(cn, CTX_B, "SELECT count(*) FROM device_identifiers;")
        record("ISOLATION B 情境看不到 A 的識別碼（0）", last(cb) == "0", "B count=" + last(cb))

        # DENY 重疊：DEV_A 同 type 第二筆 open 區間 → EXCLUDE 23P01。
        deny(cn, CTX_A, ins_identifier(DEV_A, "ble_mac", H2, vf=VF2), "23P01",
             "DENY DEV_A ble_mac 有效期重疊 → EXCLUDE 承重＝SQLSTATE 23P01")

        # DENY 查找唯一：DEV_A2（不同機、無重疊）但同 (tenant,type,hash,valid_from) → 23505。
        deny(cn, CTX_A, ins_identifier(DEV_A2, "ble_mac", H1, vf=VF1), "23505",
             "DENY 同一識別碼 (tenant,type,hash,valid_from) 跨機重複 → 唯一承重＝SQLSTATE 23505")

        # DENY 跨租戶 identifier→device：A 情境指 B 的 device → 複合 FK 23503。
        deny(cn, CTX_A, ins_identifier(DEV_B, "serial", H2, vf=VF2), "23503",
             "DENY A 的 identifier 指 B 的 device → 複合 FK (tenant,device) 承重＝SQLSTATE 23503")

        # DENY 列舉：identifier_type 非列舉 → 23514。
        deny(cn, CTX_A, ins_identifier(DEV_A2, "bogus_type", H2, vf=VF2), "23514",
             "DENY identifier_type 非列舉 → CHECK 承重＝SQLSTATE 23514")

        # DENY 期間：valid_until ≤ valid_from → 23514。
        deny(cn, CTX_A, ins_identifier(DEV_A2, "imei", H2, vf=VF2, vu="2026-05-01 00:00:00+08"), "23514",
             "DENY valid_until ≤ valid_from → CHECK 承重＝SQLSTATE 23514")

        # ── asset_device_bindings ────────────────────────────────
        # ALLOW：A 綁 ASSET_A/DEV_A primary_tag（bound_by=PRIN_A）。
        rc, _, err = run_as_api(cn, CTX_A, ins_binding(ASSET_A, DEV_A, "primary_tag", PRIN_A))
        record("ALLOW A 綁 ASSET_A/DEV_A primary_tag → 成功", rc == 0, (err.strip().splitlines() or [""])[-1] if rc != 0 else "")

        # ISOLATION：A 見 1、B 見 0。
        _, cba, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM asset_device_bindings;")
        record("ISOLATION A 情境只見自己的 binding（1）", last(cba) == "1", "A count=" + last(cba))
        _, cbb, _ = run_as_api(cn, CTX_B, "SELECT count(*) FROM asset_device_bindings;")
        record("ISOLATION B 情境看不到 A 的 binding（0）", last(cbb) == "0", "B count=" + last(cbb))

        # DENY 同 device 有效 primary_tag 僅一筆：再建一筆（同 DEV_A、active）→ partial unique 23505。
        deny(cn, CTX_A, ins_binding(ASSET_A, DEV_A, "primary_tag", PRIN_A, vf=VF2), "23505",
             "DENY DEV_A 第二筆有效 primary_tag → partial unique 承重＝SQLSTATE 23505")

        # DENY 跨租戶 device：A 綁 B 的 device → 23503。
        deny(cn, CTX_A, ins_binding(ASSET_A, DEV_B, "tracker", PRIN_A), "23503",
             "DENY A 的 binding 指 B 的 device → 複合 FK 承重＝SQLSTATE 23503")

        # DENY 跨租戶 asset：A 綁 B 的 asset → 23503。
        deny(cn, CTX_A, ins_binding(ASSET_B, DEV_A2, "tracker", PRIN_A), "23503",
             "DENY A 的 binding 指 B 的 asset → 複合 FK 承重＝SQLSTATE 23503")

        # DENY 跨租戶 bound_by：A 綁自己 asset/device 但 bound_by 指 B 的 principal → 23503。
        deny(cn, CTX_A, ins_binding(ASSET_A, DEV_A2, "tracker", PRIN_B), "23503",
             "DENY bound_by 指 B 的 principal → 複合 FK (tenant,bound_by) 承重＝SQLSTATE 23503")

        # DENY 列舉：binding_role / bind_method 非列舉 → 23514。
        deny(cn, CTX_A, ins_binding(ASSET_A, DEV_A2, "bogus_role", PRIN_A), "23514",
             "DENY binding_role 非列舉 → CHECK 承重＝SQLSTATE 23514")
        deny(cn, CTX_A, ins_binding(ASSET_A, DEV_A2, "tracker", PRIN_A, method="bogus"), "23514",
             "DENY bind_method 非列舉 → CHECK 承重＝SQLSTATE 23514")

        # 解綁＝填 valid_until（UPDATE，不刪）→ 同 device 可再建有效 primary_tag（partial unique 釋放，承重閉合）。
        rc, _, err = run_as_api(cn, CTX_A,
                                "UPDATE asset_device_bindings SET valid_until='2026-07-01 00:00:00+08' "
                                "WHERE device_id='%s' AND binding_role='primary_tag' AND valid_until IS NULL;" % DEV_A)
        record("解綁＝填 valid_until（UPDATE 不刪）→ 成功", rc == 0, (err.strip().splitlines() or [""])[-1] if rc != 0 else "")
        rc, _, err = run_as_api(cn, CTX_A, ins_binding(ASSET_A, DEV_A, "primary_tag", PRIN_A, vf="2026-07-02 00:00:00+08"))
        record("解綁後 → 同 device 可再建有效 primary_tag（partial unique 釋放，承重閉合）",
               rc == 0, (err.strip().splitlines() or [""])[-1] if rc != 0 else "")

        # DENY 不採信 body：A 情境把 binding.tenant 寫成 B（用 B 的 asset/device/bound_by，FK 成立）→ RLS WITH CHECK 擋。
        spoof = ins_binding(ASSET_B, DEV_B, "companion_mobile", PRIN_B, tenant_literal=TB)
        rc, _, err = run_as_api(cn, CTX_A, spoof)
        record("DENY A 情境把 binding.tenant 寫成 B（惡意 body、FK 成立）→ RLS WITH CHECK 擋（不採信 body）",
               rc != 0 and "row-level security" in err, "rc=%d err=%s" % (rc, (err.strip().splitlines() or [""])[-1][-70:]))

        # DENY 無情境：fail-closed。
        rc, _, err = run_as_api(cn, "", ins_binding(ASSET_A, DEV_A2, "tracker", PRIN_A))
        record("DENY 無情境寫 binding → fail-closed（擋下）", rc != 0,
               "rc=%d err=%s" % (rc, (err.strip().splitlines() or [""])[-1][-70:]))

        # MUTATION（成對承重）：關 asset_device_bindings RLS → 同型越權穿透 → finally 復原。
        try:
            rc_dis, _, e_dis = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                                   "ALTER TABLE asset_device_bindings DISABLE ROW LEVEL SECURITY"])
            record("mutation 前置：關閉 asset_device_bindings RLS 成功", rc_dis == 0,
                   (e_dis.strip().splitlines() or [""])[-1] if rc_dis != 0 else "")
            rc, _, err = run_as_api(cn, CTX_A, ins_binding(ASSET_B, DEV_B, "companion_mobile", PRIN_B, tenant_literal=TB))
            record("MUTATION 關閉 RLS → 同型 tenant=B 越權寫入穿透（證明 RLS 承重）",
                   rc == 0, "rc=%d err=%s" % (rc, (err.strip().splitlines() or [""])[-1][-70:] if rc != 0 else "穿透"))
        finally:
            rc_en, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                              "ALTER TABLE asset_device_bindings ENABLE ROW LEVEL SECURITY"])
            rc_fc, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                              "ALTER TABLE asset_device_bindings FORCE ROW LEVEL SECURITY"])
            record("finally 復原 RLS（ENABLE+FORCE）回傳碼皆 0（容器不殘留關閉狀態）",
                   rc_en == 0 and rc_fc == 0, "enable_rc=%d force_rc=%d" % (rc_en, rc_fc))

        # 復原後：同型 spoof 又被擋（承重對照閉合）。
        rc, _, err = run_as_api(cn, CTX_A, ins_binding(ASSET_B, DEV_B, "companion_mobile", PRIN_B, tenant_literal=TB))
        record("復原 RLS 後 → 同型 spoof 又被擋（承重對照閉合）",
               rc != 0 and "row-level security" in err,
               "rc=%d err=%s" % (rc, (err.strip().splitlines() or [""])[-1][-70:]))

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for r in results if r[1]), len(results))
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-T06A" / "commands" / "verify-bindings-db-summary.txt"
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
