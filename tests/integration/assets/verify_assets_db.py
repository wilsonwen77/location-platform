#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T05 assets 層 RLS／複合 FK／情境承重 即時資料庫驗收（SQL 級）。

延續 T04 verify_auth_db.py 模式：固定 digest 容器、套 0001-0007、以 app_api 角色在交易內
SET LOCAL app.* 情境，證明 assets CRUD 的紅線鏈：
  - 租戶隔離（A 看不到 B 的 asset）＝RLS 承重；
  - 跨租戶引用拒絕（A 的 asset 指 B 的 site）＝複合 FK (tenant_id,site_id)→sites 擋 23503；
  - tenant 由情境決定、不採信 body：INSERT 的 tenant_id 取 app.current_tenant()，
    惡意把 tenant 寫成別租戶 → RLS WITH CHECK 擋（承重）；關掉情境→fail-closed；
  - mutation：關掉 RLS → 原本被擋的越權寫入穿透 → 證明 RLS 是承重判斷（非裝飾）。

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
ASSET_A = "a5000000-0000-0000-0000-0000000000a1"
ASSET_B = "a5000000-0000-0000-0000-0000000000b1"

# 與 adapter create SQL 同形：tenant/installation 取自 DB 情境函式（非 body）。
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


INSERT_COLS = "installation_id, tenant_id, site_id, asset_code, name, asset_type"


def insert_asset(aid, site_id, code, *, tenant_literal=None):
    """tenant_literal=None → tenant 取 app.current_tenant()（正路：情境決定）；
    給值 → 模擬『body 想指定別租戶』，用字面租戶寫入（應被 RLS WITH CHECK 擋）。
    criticality/status/row_version 走 DB DEFAULT。"""
    tenant_expr = "'%s'" % tenant_literal if tenant_literal else "app.current_tenant()"
    return ("INSERT INTO assets (id, %s) VALUES ('%s', app.current_installation(), %s, '%s', '%s', 'x', 'equipment');"
            % (INSERT_COLS, aid, tenant_expr, site_id, code))


def main():
    external = os.environ.get("LOC_DB_CONTAINER")
    own = external is None
    cn = external or ("loc-t05-assets-db-%d" % int(time.time()))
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
        record("migration 0001-0007 乾淨套用", True, "%d 檔" % len(files))

        rc, _, err = psql_script(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES
 ('{TA}','{INST}','tenantA','A'),('{TB}','{INST}','tenantB','B');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A1}','{INST}','{TA}','siteA1','Site A1'),
 ('{SITE_B1}','{INST}','{TB}','siteB1','Site B1');
""")
        record("seed 兩租戶兩站點", rc == 0, (err.strip().splitlines() or [""])[-1] if rc != 0 else "")

        # ALLOW：A 情境建 A 的 asset（tenant 取 app.current_tenant()）。
        rc, _, err = run_as_api(cn, CTX_A, insert_asset(ASSET_A, SITE_A1, "A-001"))
        record("ALLOW A 情境建 asset（tenant 由 app.current_tenant 寫入）→ 成功",
               rc == 0, (err.strip().splitlines() or [""])[-1] if rc != 0 else "")
        _, who, _ = run_as_api(cn, CTX_A, "SELECT tenant_id FROM assets WHERE id='%s';" % ASSET_A)
        record("tenant 由情境決定：新 asset.tenant_id = A（非 body）", last(who) == TA, "tenant=" + last(who))

        # ALLOW：B 情境建 B 的 asset。
        rc, _, err = run_as_api(cn, CTX_B, insert_asset(ASSET_B, SITE_B1, "B-001"))
        record("ALLOW B 情境建自己 asset → 成功", rc == 0,
               (err.strip().splitlines() or [""])[-1] if rc != 0 else "")

        # ISOLATION：A 只見自己的 asset（1），看不到 B 的。
        _, ca, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM assets;")
        record("ISOLATION A 情境只見 1 列（自己）", last(ca) == "1", "A count=" + last(ca))
        _, cab, _ = run_as_api(cn, CTX_A, "SELECT count(*) FROM assets WHERE id='%s';" % ASSET_B)
        record("ISOLATION A 看不到 B 的 asset（0）", last(cab) == "0", "A見B=" + last(cab))

        # DENY 跨租戶引用：A 情境建 asset（tenant=A 由情境）指向 B 的 site → 複合 FK (tenant_id,site_id) 無 (A,SITE_B1) → 擋。
        rc, _, err = run_as_api(cn, CTX_A, insert_asset("a5000000-0000-0000-0000-0000000000c1", SITE_B1, "A-EVIL"))
        is_fk = "foreign key constraint" in err or "_site_id_fkey" in err
        record("DENY A 的 asset 指 B 的 site → 複合 FK (tenant_id,site_id) 承重（擋下）",
               rc != 0 and is_fk, "rc=%d err=%s" % (rc, (err.strip().splitlines() or [""])[-1][-70:]))

        # 不採信 body（baseline，RLS 開）：A 情境但把 tenant 寫成 B、site 用 B 自己的 SITE_B1（FK 成立，隔離出 RLS 這道關卡）
        # → RLS WITH CHECK（tenant_id=B ≠ current_tenant()=A）擋下。
        spoof = insert_asset("a5000000-0000-0000-0000-0000000000c2", SITE_B1, "SPOOF", tenant_literal=TB)
        rc, _, err = run_as_api(cn, CTX_A, spoof)
        is_rls = "row-level security" in err
        record("DENY A 情境把 tenant 寫成 B（惡意 body、FK 成立）→ RLS WITH CHECK 擋（不採信 body、承重）",
               rc != 0 and is_rls, "rc=%d err=%s" % (rc, (err.strip().splitlines() or [""])[-1][-70:]))

        # DENY 無情境：不 SET app.* → current_*()=NULL → RLS WITH CHECK 比對不中 → fail-closed。
        rc, _, err = run_as_api(cn, "", insert_asset("a5000000-0000-0000-0000-0000000000c3", SITE_A1, "A-NOCTX"))
        record("DENY 無情境建 asset → fail-closed（擋下，非寫入）", rc != 0,
               "rc=%d err=%s" % (rc, (err.strip().splitlines() or [""])[-1][-70:]))

        # MUTATION（成對承重：關守衛→穿透、復原→又擋下）：DISABLE 納入 try，保證任何例外/逾時都走到
        # finally 復原；finally 檢查 ENABLE+FORCE 回傳碼（復原失敗→斷言轉紅，不靜默殘留給外部容器）。
        restored = False
        try:
            rc_dis, _, e_dis = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                                   "ALTER TABLE assets DISABLE ROW LEVEL SECURITY"])
            record("mutation 前置：關閉 assets RLS 成功", rc_dis == 0,
                   (e_dis.strip().splitlines() or [""])[-1] if rc_dis != 0 else "")
            rc, _, err = run_as_api(cn, CTX_A,
                                    insert_asset("a5000000-0000-0000-0000-0000000000c4", SITE_B1, "SPOOF-MUT", tenant_literal=TB))
            record("MUTATION 關閉 RLS → 同型 tenant=B 越權寫入穿透（證明 RLS 承重）",
                   rc == 0, "rc=%d err=%s" % (rc, (err.strip().splitlines() or [""])[-1][-70:] if rc != 0 else "穿透"))
        finally:
            rc_en, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                              "ALTER TABLE assets ENABLE ROW LEVEL SECURITY"])
            rc_fc, _, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
                              "ALTER TABLE assets FORCE ROW LEVEL SECURITY"])
            restored = (rc_en == 0 and rc_fc == 0)
            record("finally 復原 RLS（ENABLE+FORCE）回傳碼皆 0（容器不殘留關閉狀態）",
                   restored, "enable_rc=%d force_rc=%d" % (rc_en, rc_fc))

        # 復原後：同型 spoof 又被 RLS 擋下（閉合承重對照；若復原未成功此處會轉紅）。
        rc, _, err = run_as_api(cn, CTX_A,
                                insert_asset("a5000000-0000-0000-0000-0000000000c5", SITE_B1, "SPOOF-RESTORE", tenant_literal=TB))
        record("復原 RLS 後 → 同型 spoof 又被擋（承重對照閉合、確認 RLS 已復原）",
               rc != 0 and "row-level security" in err,
               "rc=%d err=%s" % (rc, (err.strip().splitlines() or [""])[-1][-70:]))

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for r in results if r[1]), len(results))
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-T05" / "commands" / "verify-assets-db-summary.txt"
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
