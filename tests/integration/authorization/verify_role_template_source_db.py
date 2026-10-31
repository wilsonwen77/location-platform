#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-ROLE-TEMPLATE-SOURCE（執行期授權依「來源」非「code 撞名」真 DB 活證）。

taskId: location-platform-role-template-source-20261031｜risk: L（授權/RBAC）
frozen intent sha256: b1ac2892595e61d3844d27b3166f3fd04513272d61d94ef60f72b1b0cbd928c5

關鍵發現（本卡勘查）：以 code 辨識的補權只存在於歷史一次性 migration 0018 bootstrap
（`INSERT role_capability_grants ... WHERE r.code IN ('tenant_admin','site_manager','shift_lead','operator')`）。
執行期授予走 0020 app.apply_role_revision_grants＝依 revision 宣告能力授予，已來源正確；
且 0020 REVOKE app_api 對 role_capability_grants 的直接 INSERT/DELETE。tenant_roles 無範本來源欄位。

故本卡（B 範圍，不碰 migration/不碰既有授權資料）以執行期負向活證證明：
  同 code 自建角色（grants 來自自身、未含 safety.sos.trigger_self）在執行期**不得** trigger_self；
  code 撞名不會讓它自動取得範本能力。並以 MUTATION 重現「若以 code 辨識回填（0018 向量）」確會洩漏，
  佐證「依來源（角色實際 grants）」為承重判準；BLOCKED 證 app_api 執行期無法以 code 後門直授。

四面：
  ALLOW      ：角色實際被授的能力 → has_capability=True。
  DENY（核心）：同 code（operator）自建角色、grants 無 trigger_self → has_capability(trigger_self)=False（不因 code 撞名自動得）。
  MUTATION   ：owner 級模擬 0018 `code IN('operator')` 回填 → 洩漏 trigger_self（證 code-based 為洩漏向量＝歷史 0018）。
  BLOCKED    ：app_api 直接 INSERT role_capability_grants → 42501（0020 REVOKE，執行期無法以 code 後門授）。
  ISOLATION  ：跨租戶 B 情境不得見/授 A 的角色能力。
退出碼：全 PASS=0；任一 FAIL／基礎設施／依賴缺=非零（fail-closed）。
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
sys.path.insert(0, str(PLATFORM_ROOT / "apps" / "api-host" / "src"))

try:
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import DBAPIError
except Exception as exc:  # noqa: BLE001
    print("DEP-FAIL sqlalchemy 不可用：%s" % exc, file=sys.stderr)
    sys.exit(3)

from scripts.evidence_output import EvidencePublishError, publish_evidence_text  # noqa: E402
from modules.authorization.adapters.role_sql import SqlRoleRepository  # noqa: E402

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"
HOSTPORT = os.environ.get("LOC_ROLE_SRC_DB_HOSTPORT", "55444")

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
SITE_A1 = "50000000-0000-0000-0000-0000000000a1"
SITE_B1 = "50000000-0000-0000-0000-0000000000b1"
PA = "c1000000-0000-0000-0000-0000000000a1"   # tenant A，指派到同 code 自建 operator
PB = "c1000000-0000-0000-0000-0000000000b1"   # tenant B
R_OPER = "c2000000-0000-0000-0000-0000000000a1"   # tenant A 自建角色，code='operator'（撞標準範本 code），僅 assets.asset.read
R_B = "c2000000-0000-0000-0000-0000000000b1"      # tenant B 角色

CTX_A = "SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s'; SET LOCAL app.site_ids='%s';" % (INST, TA, SITE_A1)
CTX_B = "SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s'; SET LOCAL app.site_ids='%s';" % (INST, TB, SITE_B1)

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


def main():
    cn = "loc-role-src-%d" % int(time.time())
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
        excl = set(x.strip() for x in os.environ.get("LOC_MIG_EXCLUDE", "").split(",") if x.strip())
        files = [f for f in sorted(MIG_DIR.glob("0*.sql")) if f.name not in excl]
        record("dependency：完整套用全部 migration（%d 檔、無排除）" % len(full), [f.name for f in files] == full)
        for f in files:
            rc, _, e = psql(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                record("migration 套用 " + f.name, False, (e.strip().splitlines() or ["rc=%d" % rc])[-1])
                return 1
        record("migration 全套用（含 0015/0017/0018/0020 授權地基）", True)

        # seed：tenant A 自建角色 code='operator'（撞標準範本 code），只授 assets.asset.read（非 trigger_self）。
        # safety.sos.trigger_self 由 0018 建立於 permission_capabilities；此處不授予該角色（模擬「客戶自建、未含 SOS 能力」）。
        rc, _, e = psql(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES ('{TA}','{INST}','tA','A'),('{TB}','{INST}','tB','B');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A1}','{INST}','{TA}','sA1','SA1'),('{SITE_B1}','{INST}','{TB}','sB1','SB1');
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name) VALUES
 ('{PA}','{INST}','{TA}','sub-a','A'),('{PB}','{INST}','{TB}','sub-b','B');
INSERT INTO tenant_roles (id, installation_id, tenant_id, code, name, status) VALUES
 ('{R_OPER}','{INST}','{TA}','operator','客戶自建 operator','active'),
 ('{R_B}','{INST}','{TB}','operator','B operator','active');
INSERT INTO role_capability_grants (installation_id, tenant_id, role_id, capability_code) VALUES
 ('{INST}','{TA}','{R_OPER}','assets.asset.read');
INSERT INTO role_assignments (installation_id, tenant_id, principal_id, role_id, site_id, status, valid_from, valid_until) VALUES
 ('{INST}','{TA}','{PA}','{R_OPER}', NULL, 'active', now()-interval '1 day', NULL),
 ('{INST}','{TB}','{PB}','{R_B}', NULL, 'active', now()-interval '1 day', NULL);
""")
        record("seed：tenant A 自建 operator（僅 assets.asset.read、無 trigger_self）＋指派 PA", rc == 0,
               (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        engine = create_engine("postgresql+psycopg2://%s:%s@127.0.0.1:%s/%s" % (PGUSER, PGPW, HOSTPORT, PGDB), future=True)

        def run_ctx(ctxsql, fn):
            with engine.connect() as conn:
                trans = conn.begin()
                try:
                    conn.execute(text("SET LOCAL ROLE app_api"))
                    for stmt in [s for s in ctxsql.split(";") if s.strip()]:
                        conn.execute(text(stmt))
                    out = fn(conn)
                    trans.commit()
                    return out
                except Exception:
                    trans.rollback()
                    raise

        # ── ALLOW：角色實際被授的能力 assets.asset.read → True ──
        allow = run_ctx(CTX_A, lambda c: SqlRoleRepository(c).has_capability(PA, "assets.asset.read", SITE_A1))
        record("ALLOW：自建 operator 實際被授 assets.asset.read → has_capability=True", allow is True, "got=%s" % allow)

        # ── DENY（核心，驗收#2）：同 code='operator' 自建角色、未授 trigger_self → False（不因撞名自動得範本能力）──
        deny = run_ctx(CTX_A, lambda c: SqlRoleRepository(c).has_capability(PA, "safety.sos.trigger_self", SITE_A1))
        record("DENY（核心）：同 code 自建 operator 未授 trigger_self → has_capability=False（code 撞名不自動得範本能力）",
               deny is False, "got=%s" % deny)

        # ── MUTATION（QF-19 第0層，故意違規重現歷史 0018 向量）：owner 級以 `code IN('operator')` 回填 trigger_self ──
        # 證明「以 code 辨識回填」確會讓同 code 自建角色洩漏得到範本能力（即 0018:52-55 的歷史風險）；
        # 對照 DENY：執行期依來源（角色實際 grants）不會如此。回填後清除，不留污染。
        mut = psql(cn, f"""
INSERT INTO role_capability_grants (installation_id, tenant_id, role_id, capability_code)
SELECT r.installation_id, r.tenant_id, r.id, 'safety.sos.trigger_self'
FROM tenant_roles r WHERE r.status='active' AND r.tenant_id='{TA}' AND r.code IN ('operator')
ON CONFLICT DO NOTHING;
""")
        leaked = run_ctx(CTX_A, lambda c: SqlRoleRepository(c).has_capability(PA, "safety.sos.trigger_self", SITE_A1))
        record("MUTATION：owner 級 code IN('operator') 回填 → 同 code 自建角色洩漏得 trigger_self（證 code-based 為洩漏向量＝歷史 0018）",
               mut[0] == 0 and leaked is True, "rc=%s leaked=%s" % (mut[0], leaked))
        # 清除 mutation 污染，回復 DENY 狀態
        psql(cn, f"""DELETE FROM role_capability_grants WHERE tenant_id='{TA}' AND role_id='{R_OPER}' AND capability_code='safety.sos.trigger_self';""")
        deny2 = run_ctx(CTX_A, lambda c: SqlRoleRepository(c).has_capability(PA, "safety.sos.trigger_self", SITE_A1))
        record("MUTATION 清除後：trigger_self 回 False（確認洩漏僅來自 code-based 回填、非執行期來源路徑）", deny2 is False, "got=%s" % deny2)

        # ── BLOCKED（故意違規活證）：app_api 執行期直接 INSERT role_capability_grants → 42501（0020 REVOKE）──
        blocked_code = None
        try:
            run_ctx(CTX_A, lambda c: c.execute(text(
                "INSERT INTO role_capability_grants (installation_id, tenant_id, role_id, capability_code) "
                "VALUES (app.current_installation(), app.current_tenant(), CAST(:rid AS uuid), 'safety.sos.trigger_self')"
            ), {"rid": R_OPER}))
            blocked_code = "NO-ERROR"
        except DBAPIError as ex:  # noqa: BLE001
            blocked_code = getattr(getattr(ex, "orig", None), "pgcode", None) or "DBAPIError"
        record("BLOCKED：app_api 執行期直接 INSERT role_capability_grants → 被擋（0020 REVOKE，無法以 code 後門授）",
               blocked_code == "42501", "pgcode=%s" % blocked_code)
        # 確認未因 BLOCKED 嘗試而污染：trigger_self 仍 False
        deny3 = run_ctx(CTX_A, lambda c: SqlRoleRepository(c).has_capability(PA, "safety.sos.trigger_self", SITE_A1))
        record("BLOCKED 後：trigger_self 仍 False（後門未得逞、零寫入）", deny3 is False, "got=%s" % deny3)

        # ── ISOLATION：跨租戶 B 情境讀 A principal 能力 → False（RLS 擋）──
        xt = run_ctx(CTX_B, lambda c: SqlRoleRepository(c).has_capability(PA, "assets.asset.read", SITE_A1))
        record("ISOLATION：B 情境讀 A principal 能力 → False（RLS 擋跨租戶）", xt is False, "got=%s" % xt)

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for r in results if r[1]), len(results))
        summary += ("關鍵結論：執行期授權依角色實際 grants（來源）判斷；code 撞名不自動授範本能力。"
                    "唯一 code-based 洩漏向量＝歷史一次性 migration 0018 bootstrap（已套用），"
                    "列殘留 R-ROLE-0018-HISTORICAL-BOOTSTRAP、待另開 Wilson migration 校正卡。\n")
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-ROLE-TEMPLATE-SOURCE" / "commands" / "verify-role-template-source-summary.txt"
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
