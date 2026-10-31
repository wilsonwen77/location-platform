#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-ROLE-0018-HISTORICAL-CORRECTION — dry-run 影響清單（只讀、不撤銷、測試庫）。

taskId: location-platform-role-0018-historical-correction-20261031｜risk: L（動既有授權資料）
frozen intent sha256: 779ee9bec7e4aa0914425aee2854844a981cff2611620a05dd8a5672233120e4

硬前置（QF-10）：撤銷前必出 dry-run 影響清單供審。本檔只讀選取「將被撤銷的 grant」，不 DELETE 任何列。
外科判準（只撤符合三者的 role_capability_grants）：
  (a) 能力屬標準範本能力：capability_code ∈ role_template_capabilities；
  (b) 角色 code 撞標準範本 code：tenant_roles.code ∈ role_template_versions.code；
  (c) 無範本來源綁定：不存在 tenant_role_revisions（role_code 同、template_code IS NOT NULL）。
正當由範本佈建（有 template_code 來源 revision）之角色一律不選。

seed 情境（測試庫，模擬歷史 0018 撞名誤授與正當佈建並存）：
  - 租戶A 自建 operator（無 template 來源 revision）＋誤授 safety.sos.trigger_self → 應被選（撤銷目標）。
  - 租戶A 正當 site_manager（有 template_code 來源 revision）＋safety.sos.trigger_self → 不選（正當）。
  - 租戶A 自建 custom_role（非標準 code）＋safety.sos.trigger_self → 不選（code 未撞標準）。
  - 租戶B 正當 operator（有 template 來源 revision）＋safety.sos.trigger_self → 不選（正當、且跨租戶 RLS）。
退出碼：全 PASS=0；任一 FAIL／基礎設施=非零（fail-closed）。只讀：執行後 DB grant 列數不變。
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

try:
    from sqlalchemy import create_engine, text
except Exception as exc:  # noqa: BLE001
    print("DEP-FAIL sqlalchemy 不可用：%s" % exc, file=sys.stderr)
    sys.exit(3)

from scripts.evidence_output import EvidencePublishError, publish_evidence_text  # noqa: E402

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"
HOSTPORT = os.environ.get("LOC_0018_DRYRUN_DB_HOSTPORT", "55445")

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
R_A_OPER = "c2000000-0000-0000-0000-0000000000a1"   # A 自建 operator（無來源）→撤
R_A_SITE = "c2000000-0000-0000-0000-0000000000a2"   # A 正當 site_manager（有來源）→不撤
R_A_CUST = "c2000000-0000-0000-0000-0000000000a3"   # A 自建 custom_role（非標準 code）→不撤
R_B_OPER = "c2000000-0000-0000-0000-0000000000b1"   # B 正當 operator（有來源）→不撤

results = []


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (" :: " + detail) if detail else ""), flush=True)


def sh(args, data=None, timeout=120):
    r = subprocess.run(args, input=data, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode, (r.stdout or ""), (r.stderr or "")


def psql(cn, body):
    return sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-v", "ON_ERROR_STOP=1", "-f", "-"], data=body)


def wait_ready(cn, tries=60):
    for _ in range(tries):
        rc, out, _ = sh(["docker", "exec", cn, "psql",
                         "postgresql://%s:%s@127.0.0.1:5432/%s" % (PGUSER, PGPW, PGDB), "-tAc", "SELECT 1"])
        if rc == 0 and out.strip() == "1":
            return True
        time.sleep(1)
    return False


# 外科 dry-run 選取 SQL（只讀）：符合 (a)標準範本能力 ∧ (b)撞標準範本 code ∧ (c)無範本來源綁定 的 grant。
DRYRUN_SELECT = """
SELECT g.tenant_id, r.code AS role_code, r.id AS role_id, g.capability_code
FROM role_capability_grants g
JOIN tenant_roles r ON r.tenant_id = g.tenant_id AND r.id = g.role_id
WHERE g.capability_code IN (SELECT DISTINCT capability_code FROM role_template_capabilities)
  AND r.code IN (SELECT DISTINCT code FROM role_template_versions)
  AND NOT EXISTS (
    SELECT 1 FROM tenant_role_revisions rev
    WHERE rev.tenant_id = r.tenant_id AND rev.role_code = r.code AND rev.template_code IS NOT NULL
  )
ORDER BY g.tenant_id, r.code, g.capability_code
"""


def main():
    cn = "loc-0018-dry-%d" % int(time.time())
    rc, _, err = sh(["docker", "run", "-d", "--name", cn, "-p", "%s:5432" % HOSTPORT,
                     "-e", "POSTGRES_USER=%s" % PGUSER, "-e", "POSTGRES_PASSWORD=%s" % PGPW,
                     "-e", "POSTGRES_DB=%s" % PGDB, IMAGE])
    if rc != 0:
        print("INFRA-FAIL 容器啟動: " + err.strip(), file=sys.stderr)
        return 2
    engine = None
    try:
        if not wait_ready(cn):
            print("INFRA-FAIL 容器未就緒", file=sys.stderr)
            return 2
        full = [f.name for f in sorted(MIG_DIR.glob("0*.sql"))]
        for f in sorted(MIG_DIR.glob("0*.sql")):
            rc, _, e = psql(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                record("migration 套用 " + f.name, False, (e.strip().splitlines() or ["rc=%d" % rc])[-1])
                return 1
        record("dependency：完整套用全部 migration（%d 檔）" % len(full), True)

        # seed：四角色＋誤授/正當 grant＋來源 revision（正當者有 template_code，自建者無）。
        rc, _, e = psql(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES ('{TA}','{INST}','tA','A'),('{TB}','{INST}','tB','B');
-- proposed_by FK 目標：先 seed 兩位 principal（A/B 各一），供 tenant_role_revisions 參照。
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name) VALUES
 ('a0000000-0000-0000-0000-0000000000a1','{INST}','{TA}','sub-rev-a','RevA'),
 ('a0000000-0000-0000-0000-0000000000a2','{INST}','{TB}','sub-rev-b','RevB');
INSERT INTO tenant_roles (id, installation_id, tenant_id, code, name, status) VALUES
 ('{R_A_OPER}','{INST}','{TA}','operator','A 自建 operator','active'),
 ('{R_A_SITE}','{INST}','{TA}','site_manager','A 正當 site_manager','active'),
 ('{R_A_CUST}','{INST}','{TA}','custom_role','A 自建非標準','active'),
 ('{R_B_OPER}','{INST}','{TB}','operator','B 正當 operator','active');
-- 誤授/能力 grant：四角色都掛 safety.sos.trigger_self（標準範本能力）
INSERT INTO role_capability_grants (installation_id, tenant_id, role_id, capability_code) VALUES
 ('{INST}','{TA}','{R_A_OPER}','safety.sos.trigger_self'),
 ('{INST}','{TA}','{R_A_SITE}','safety.sos.trigger_self'),
 ('{INST}','{TA}','{R_A_CUST}','safety.sos.trigger_self'),
 ('{INST}','{TB}','{R_B_OPER}','safety.sos.trigger_self');
-- 範本來源 revision：正當角色（A site_manager、B operator）有 template_code 來源；自建者無。
INSERT INTO tenant_role_revisions
 (installation_id, tenant_id, role_code, template_code, template_version, reason, scope, content_hash, idempotency_key, request_hash, proposed_by, status) VALUES
 ('{INST}','{TA}','site_manager','site_manager',2,'legit','{{}}','h1','k1','rh1','a0000000-0000-0000-0000-0000000000a1','ACTIVE'),
 ('{INST}','{TB}','operator','operator',2,'legit','{{}}','h2','k2','rh2','a0000000-0000-0000-0000-0000000000a2','ACTIVE');
""")
        record("seed：A 自建 operator(誤授)／A 正當 site_manager(有來源)／A custom_role(非標準)／B 正當 operator(有來源、跨租戶)",
               rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        engine = create_engine("postgresql+psycopg2://%s:%s@127.0.0.1:%s/%s" % (PGUSER, PGPW, HOSTPORT, PGDB), future=True)

        # 撤前 grant 總數（只讀基準）
        with engine.connect() as c:
            before = c.execute(text("SELECT count(*) FROM role_capability_grants")).scalar()

        # ── dry-run 選取（只讀）──
        with engine.connect() as c:
            rows = [dict(m._mapping) for m in c.execute(text(DRYRUN_SELECT))]
        selected = {(str(r["role_code"]), str(r["capability_code"]), str(r["role_id"])) for r in rows}

        # DENY（核心）：A 自建 operator 的誤授 grant 應入選
        record("DENY（撤誤授）：A 自建 operator(無來源)＋safety.sos.trigger_self → 入 dry-run 清單",
               ("operator", "safety.sos.trigger_self", R_A_OPER) in selected, "rows=%s" % [(r["role_code"], r["capability_code"]) for r in rows])
        # ALLOW（保留正當）：A 正當 site_manager（有來源）不入選
        record("ALLOW（保留正當）：A site_manager(有範本來源) 不入清單", (R_A_SITE not in {r["role_id"] and str(r["role_id"]) for r in rows}) and all(str(r["role_id"]) != R_A_SITE for r in rows))
        # dependency：非標準 code 的自建 custom_role 不入選（code 未撞標準）
        record("dependency：A custom_role(非標準 code) 不入清單（code 未撞標準範本）", all(str(r["role_id"]) != R_A_CUST for r in rows))
        # 跨租戶：B 正當 operator（有來源）不入選
        record("ISOLATION：B operator(有來源、跨租戶) 不入清單", all(str(r["role_id"]) != R_B_OPER for r in rows))
        # 外科精準：清單只含 A 自建 operator 一筆
        record("外科精準：dry-run 清單恰 1 筆＝A 自建 operator 誤授（正當/非標準/跨租戶皆未誤選）",
               len(rows) == 1 and str(rows[0]["role_id"]) == R_A_OPER, "count=%d" % len(rows))

        # ── MUTATION：放寬判準（移除 (c) 無範本來源）→ 會誤選正當角色（證 (c) 承重、外科精準）──
        with engine.connect() as c:
            relaxed = [dict(m._mapping) for m in c.execute(text("""
SELECT r.id AS role_id FROM role_capability_grants g
JOIN tenant_roles r ON r.tenant_id=g.tenant_id AND r.id=g.role_id
WHERE g.capability_code IN (SELECT DISTINCT capability_code FROM role_template_capabilities)
  AND r.code IN (SELECT DISTINCT code FROM role_template_versions)
"""))]
        relaxed_ids = {str(r["role_id"]) for r in relaxed}
        record("MUTATION：放寬判準(移除『無範本來源』)→ 誤選正當 site_manager/B operator（證 (c) 來源判定為承重、外科精準）",
               R_A_SITE in relaxed_ids and R_B_OPER in relaxed_ids and len(relaxed_ids) > 1, "relaxed_ids=%d" % len(relaxed_ids))

        # ── 只讀確認：dry-run 後 grant 總數不變（未 DELETE）──
        with engine.connect() as c:
            after = c.execute(text("SELECT count(*) FROM role_capability_grants")).scalar()
        record("只讀保證：dry-run 後 role_capability_grants 列數不變（未撤銷任何列）", before == after, "before=%s after=%s" % (before, after))

        # 影響清單文字
        impact = "影響清單（將被撤銷的 grant；測試庫 seed 情境、非正式資料）：\n"
        for r in rows:
            impact += "  - tenant=%s role_code=%s capability=%s（判定：無範本來源綁定→撞名誤授）\n" % (r["tenant_id"], r["role_code"], r["capability_code"])
        impact += "  不動（正當範本來源/非標準 code/跨租戶）：A site_manager、A custom_role、B operator。\n"

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for r in results if r[1]), len(results))
        summary += impact
        summary += ("結論：外科 dry-run 只選『無範本來源綁定＋撞標準 code＋標準能力』之誤授 grant；正當範本來源角色、"
                    "非標準 code、跨租戶皆不誤選。只讀未撤銷。對正式資料執行＝部署，須 Wilson「正式執行」另一句授權。\n")
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-ROLE-0018-HISTORICAL-CORRECTION" / "commands" / "dryrun-impact-list.txt"
        try:
            publish_evidence_text(out_f, summary + "產生時間(本機)：" + time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                                  evidence_root=PLATFORM_ROOT / "qf" / "evidence")
        except EvidencePublishError as ex:
            print("WARN summary: %s" % ex, file=sys.stderr)
        print("\n" + summary, flush=True)
        return 0 if ok else 1
    finally:
        if engine is not None:
            engine.dispose()
        sh(["docker", "rm", "-f", cn])


if __name__ == "__main__":
    sys.exit(main())
