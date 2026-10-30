#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-RBAC-ME-ROLES（真 adapter 整合＋DB 承重）：/v1/me roles 依實際角色指派四面活證。

taskId: location-platform-rbac-me-roles-20261029｜risk: L（授權/RBAC）
固定 digest 容器（發佈 host 埠）＋SQLAlchemy＋RLS 情境，實際呼叫 SqlRoleRepository.roles_for_principal 與
apps/api-host db.load_current_user（取代寫死 roles:[]）。
四面（含故意違規活證）：
  ALLOW      ：有效 active 角色指派 → roles 含該 code；load_current_user 回該 role。
  DENY       ：過期(valid_until 過)／撤銷(status=revoked)／角色停用(tenant_roles.status=inactive) → 不計；
               未指派者 roles=[]（fail-closed）；has_capability 未授權→False（後端擋，403 語意活證）。
  DEPENDENCY ：tenant-wide 指派恆計；site-scoped 僅當 site ∈ 情境 site_ids；排除 0015 可重現置入前 red。
  MUTATION/隔離：跨租戶（B 情境）讀 A principal → roles=[]（RLS）；越權不得取他人租戶角色。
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
except Exception as exc:  # noqa: BLE001
    print("DEP-FAIL sqlalchemy 不可用：%s" % exc, file=sys.stderr)
    sys.exit(3)

from scripts.evidence_output import EvidencePublishError, publish_evidence_text  # noqa: E402
from modules.authorization.adapters.role_sql import SqlRoleRepository  # noqa: E402
from api_host.db import load_current_user  # noqa: E402

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"
HOSTPORT = os.environ.get("LOC_DB_HOSTPORT", "55435")

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
SITE_A1 = "50000000-0000-0000-0000-0000000000a1"
SITE_A2 = "50000000-0000-0000-0000-0000000000a2"
SITE_B1 = "50000000-0000-0000-0000-0000000000b1"
PA1 = "c1000000-0000-0000-0000-0000000000a1"  # tenant A，有 cop_viewer
PA2 = "c1000000-0000-0000-0000-0000000000a2"  # tenant A，無有效角色
PB1 = "c1000000-0000-0000-0000-0000000000b1"  # tenant B
R_COP = "c2000000-0000-0000-0000-0000000000a1"   # cop_viewer active
R_EXP = "c2000000-0000-0000-0000-0000000000a2"   # expired_role active（指派過期）
R_REV = "c2000000-0000-0000-0000-0000000000a3"   # revoked_role active（指派 revoked）
R_INACT = "c2000000-0000-0000-0000-0000000000a4" # inactive_role（角色停用）
R_SITE = "c2000000-0000-0000-0000-0000000000a5"  # site_role active（site-scoped 到 SITE_A2）
R_FUT = "c2000000-0000-0000-0000-0000000000a6"   # future_role active（指派 valid_from 未來）
R_B = "c2000000-0000-0000-0000-0000000000b1"     # tenant B 角色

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


class _P:
    def __init__(self, uid):
        self.user_id = uid


def main():
    cn = "loc-rbac-me-%d" % int(time.time())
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
        record("migration 全套用（含 RBAC 0015/0017）", True)

        rc, _, e = psql(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES ('{TA}','{INST}','tA','A'),('{TB}','{INST}','tB','B');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A1}','{INST}','{TA}','sA1','SA1'),('{SITE_A2}','{INST}','{TA}','sA2','SA2'),('{SITE_B1}','{INST}','{TB}','sB1','SB1');
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name) VALUES
 ('{PA1}','{INST}','{TA}','sub-a1','A1'),('{PA2}','{INST}','{TA}','sub-a2','A2'),('{PB1}','{INST}','{TB}','sub-b1','B1');
INSERT INTO permission_capabilities (code, description, status) VALUES ('cop.view','View COP','active');
INSERT INTO tenant_roles (id, installation_id, tenant_id, code, name, status) VALUES
 ('{R_COP}','{INST}','{TA}','cop_viewer','COP Viewer','active'),
 ('{R_EXP}','{INST}','{TA}','expired_role','Expired','active'),
 ('{R_REV}','{INST}','{TA}','revoked_role','Revoked','active'),
 ('{R_INACT}','{INST}','{TA}','inactive_role','Inactive','inactive'),
 ('{R_SITE}','{INST}','{TA}','site_role','SiteRole','active'),
 ('{R_FUT}','{INST}','{TA}','future_role','FutureRole','active'),
 ('{R_B}','{INST}','{TB}','b_role','BRole','active');
INSERT INTO role_capability_grants (installation_id, tenant_id, role_id, capability_code) VALUES
 ('{INST}','{TA}','{R_COP}','cop.view');
INSERT INTO role_assignments (installation_id, tenant_id, principal_id, role_id, site_id, status, valid_from, valid_until) VALUES
 ('{INST}','{TA}','{PA1}','{R_COP}', NULL, 'active', now()-interval '1 day', NULL),
 ('{INST}','{TA}','{PA1}','{R_EXP}', NULL, 'active', now()-interval '10 day', now()-interval '1 day'),
 ('{INST}','{TA}','{PA1}','{R_REV}', NULL, 'revoked', now()-interval '1 day', NULL),
 ('{INST}','{TA}','{PA1}','{R_INACT}', NULL, 'active', now()-interval '1 day', NULL),
 ('{INST}','{TA}','{PA1}','{R_SITE}', '{SITE_A2}', 'active', now()-interval '1 day', NULL),
 ('{INST}','{TA}','{PA1}','{R_FUT}', NULL, 'active', now()+interval '1 day', NULL),
 ('{INST}','{TB}','{PB1}','{R_B}', NULL, 'active', now()-interval '1 day', NULL);
""")
        record("seed 兩租戶 principals/roles/grants/assignments", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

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

        # ── ALLOW：PA1 於 site_ids=[A1] 的有效角色 = 只 cop_viewer（過期/撤銷/停用/site-A2 皆排除）──
        roles_a1 = run_ctx(CTX_A, lambda c: SqlRoleRepository(c).roles_for_principal(PA1, [SITE_A1]))
        record("ALLOW PA1 roles（site A1）= ['cop_viewer']（過期/撤銷/停用/site-A2 皆排除）",
               roles_a1 == ["cop_viewer"], "got=%s" % roles_a1)

        # load_current_user 真接線：roles 由 DB 計得、非 []。
        me = run_ctx(CTX_A, lambda c: load_current_user(c, _P(PA1)))
        record("load_current_user：/v1/me roles 真接線（含 cop_viewer、非寫死[]）",
               me is not None and me["roles"] == ["cop_viewer"] and me["id"] == PA1, "roles=%s" % (me or {}).get("roles"))
        record("load_current_user：CurrentUser 契約欄位齊（id/tenant_id/display_name/roles/site_ids）",
               me is not None and set(me.keys()) >= {"id", "tenant_id", "display_name", "roles", "site_ids"})

        # ── DEPENDENCY：site-scoped 角色僅當 site 在情境 → 以 site_ids=[A1,A2] 應含 site_role ──
        roles_a1_2 = run_ctx(CTX_A, lambda c: SqlRoleRepository(c).roles_for_principal(PA1, [SITE_A1, SITE_A2]))
        record("DEPENDENCY site-scope：site_ids 含 A2 → site_role 納入",
               set(roles_a1_2) == {"cop_viewer", "site_role"}, "got=%s" % roles_a1_2)
        record("DEPENDENCY site-scope：site_ids 無 A2 → site_role 不納（上方 A1 已證）", "site_role" not in roles_a1)

        # ── DENY：未指派者 roles=[]（fail-closed）；has_capability 未授權→False（後端 403 語意）──
        roles_a2 = run_ctx(CTX_A, lambda c: SqlRoleRepository(c).roles_for_principal(PA2, [SITE_A1]))
        record("DENY 未指派者 PA2 roles=[]（fail-closed）", roles_a2 == [], "got=%s" % roles_a2)
        cap_a1 = run_ctx(CTX_A, lambda c: SqlRoleRepository(c).has_capability(PA1, "cop.view", SITE_A1))
        cap_a2 = run_ctx(CTX_A, lambda c: SqlRoleRepository(c).has_capability(PA2, "cop.view", SITE_A1))
        record("DENY has_capability：PA1 cop.view=True、PA2=False（後端 fail-closed 擋）", cap_a1 is True and cap_a2 is False,
               "a1=%s a2=%s" % (cap_a1, cap_a2))

        # future valid_from 排除（Codex Minor）：未生效指派不計。
        record("DENY future valid_from：未生效角色不納（上方 A1 roles 不含 future_role）", "future_role" not in roles_a1)

        # ── MUTATION（L 級故意違規活證，QF-19 第0層）：拿掉 active/有效期/角色狀態判準的弱化查詢 ──
        # 證明這些判準為必要攔截——弱化後竟洩漏過期/撤銷/停用/未生效角色；正式 roles_for_principal 已排除（ALLOW 證）。
        weak = run_ctx(CTX_A, lambda c: set(c.execute(text(
            "SELECT DISTINCT tr.code FROM role_assignments ra "
            "JOIN tenant_roles tr ON tr.tenant_id=ra.tenant_id AND tr.id=ra.role_id "
            "WHERE ra.principal_id=CAST(:p AS uuid)"), {"p": PA1}).scalars()))
        leaked = {"expired_role", "revoked_role", "inactive_role", "future_role"} <= weak
        record("MUTATION：移除 active/有效期/角色狀態判準 → 弱化查詢洩漏過期/撤銷/停用/未生效角色（證判準為必要攔截）",
               leaked, "weak=%s" % sorted(weak))
        record("MUTATION 對照：正式 roles_for_principal 不含上述洩漏角色（判準有效）",
               not ({"expired_role", "revoked_role", "inactive_role", "future_role"} & set(roles_a1)))

        # ── 隔離：跨租戶 B 情境讀 A principal → RLS 擋、roles=[] ──
        roles_xt = run_ctx(CTX_B, lambda c: SqlRoleRepository(c).roles_for_principal(PA1, [SITE_A1]))
        record("ISOLATION：B 情境讀 A principal 角色 → []（RLS 擋跨租戶）", roles_xt == [], "got=%s" % roles_xt)
        roles_b = run_ctx(CTX_B, lambda c: SqlRoleRepository(c).roles_for_principal(PB1, [SITE_B1]))
        record("ISOLATION：B 讀自己 PB1 → ['b_role']（自租戶正常）", roles_b == ["b_role"], "got=%s" % roles_b)

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for r in results if r[1]), len(results))
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-RBAC-ME-ROLES" / "commands" / "verify-me-roles-summary.txt"
        try:
            publish_evidence_text(out_f, summary + "\n產生時間(本機)：" + time.strftime("%Y-%m-%dT%H:%M:%S%z"),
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
