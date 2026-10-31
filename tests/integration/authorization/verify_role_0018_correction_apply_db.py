#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-ROLE-0018-HISTORICAL-CORRECTION — 撤銷＋回滾＋撤後四面活證（測試庫、不碰正式資料）。

taskId: location-platform-role-0018-historical-correction-20261031｜risk: L（動既有授權資料）
frozen intent sha256: 779ee9bec7e4aa0914425aee2854844a981cff2611620a05dd8a5672233120e4

0025 校正 migration：建回滾快照表＋app.correct_0018_misgrants()/app.rollback_0018_correction()（owner-only）。
本測試以 superuser（psql）呼叫校正/回滾函式（跨租戶、INVOKER），並以 app_api RLS 情境驗 has_capability。

四面（含故意違規活證）：
  ALLOW      ：正當範本來源角色（A site_manager 有來源、B operator 有來源）撤後仍有 trigger_self。
  DENY（核心）：A 自建 operator（無來源、撞 code）撤後 has_capability(trigger_self)=False（誤授已撤）。
  dependency ：A custom_role（非標準 code）不受撤、仍有 trigger_self。
  MUTATION   ：放寬判準（移除 (c) 無來源）會多選正當 A site_manager/B operator（證 (c) 承重、外科精準）。
  ISOLATION  ：跨租戶——B operator（租戶B）正當保留；撤銷依來源非租戶。
  ROLLBACK   ：rollback_0018_correction(batch) 一鍵還原→A operator trigger_self 回復（可回滾）。
  SOS 二道門 ：trigger_self 能力門與人裝授權門獨立；本卡只動能力門、不碰二道門（has_capability 層驗）。
退出碼：全 PASS=0；任一 FAIL／基礎設施=非零（fail-closed）。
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
from modules.authorization.adapters.role_sql import SqlRoleRepository  # noqa: E402

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"
HOSTPORT = os.environ.get("LOC_0018_APPLY_DB_HOSTPORT", "55446")

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
SITE_A1 = "50000000-0000-0000-0000-0000000000a1"
SITE_B1 = "50000000-0000-0000-0000-0000000000b1"
R_A_OPER = "c2000000-0000-0000-0000-0000000000a1"   # A 自建 operator（無來源）→撤
R_A_SITE = "c2000000-0000-0000-0000-0000000000a2"   # A 正當 site_manager（有來源）→不撤
R_A_CUST = "c2000000-0000-0000-0000-0000000000a3"   # A 自建 custom_role（非標準）→不撤
R_B_OPER = "c2000000-0000-0000-0000-0000000000b1"   # B 正當 operator（有來源）→不撤
PA_OPER = "c1000000-0000-0000-0000-0000000000a1"
PA_SITE = "c1000000-0000-0000-0000-0000000000a2"
PA_CUST = "c1000000-0000-0000-0000-0000000000a3"
PB_OPER = "c1000000-0000-0000-0000-0000000000b1"
REVA = "a0000000-0000-0000-0000-0000000000a1"
REVB = "a0000000-0000-0000-0000-0000000000a2"
DEV_A = "d0000000-0000-0000-0000-0000000000a1"   # tenant A device（SOS 人裝授權門用）
SOSG_A = "e0000000-0000-0000-0000-0000000000a1"  # 既存 sos_principal_device_grant（校正不得動）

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


def psql_scalar(cn, sql):
    rc, out, err = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc", sql])
    return rc, out.strip(), err.strip()


def wait_ready(cn, tries=60):
    for _ in range(tries):
        rc, out, _ = sh(["docker", "exec", cn, "psql",
                         "postgresql://%s:%s@127.0.0.1:5432/%s" % (PGUSER, PGPW, PGDB), "-tAc", "SELECT 1"])
        if rc == 0 and out.strip() == "1":
            return True
        time.sleep(1)
    return False


def main():
    cn = "loc-0018-apply-%d" % int(time.time())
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
        record("dependency：完整套用全部 migration（%d 檔、含 0025 校正）" % len(full), True)

        rc, _, e = psql(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES ('{TA}','{INST}','tA','A'),('{TB}','{INST}','tB','B');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A1}','{INST}','{TA}','sA1','SA1'),('{SITE_B1}','{INST}','{TB}','sB1','SB1');
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name) VALUES
 ('{REVA}','{INST}','{TA}','sub-rev-a','RevA'),('{REVB}','{INST}','{TB}','sub-rev-b','RevB'),
 ('{PA_OPER}','{INST}','{TA}','pa-op','PAOp'),('{PA_SITE}','{INST}','{TA}','pa-si','PASi'),
 ('{PA_CUST}','{INST}','{TA}','pa-cu','PACu'),('{PB_OPER}','{INST}','{TB}','pb-op','PBOp');
INSERT INTO tenant_roles (id, installation_id, tenant_id, code, name, status) VALUES
 ('{R_A_OPER}','{INST}','{TA}','operator','A 自建 operator','active'),
 ('{R_A_SITE}','{INST}','{TA}','site_manager','A 正當 site_manager','active'),
 ('{R_A_CUST}','{INST}','{TA}','custom_role','A 自建非標準','active'),
 ('{R_B_OPER}','{INST}','{TB}','operator','B 正當 operator','active');
INSERT INTO role_capability_grants (installation_id, tenant_id, role_id, capability_code) VALUES
 ('{INST}','{TA}','{R_A_OPER}','safety.sos.trigger_self'),
 ('{INST}','{TA}','{R_A_SITE}','safety.sos.trigger_self'),
 ('{INST}','{TA}','{R_A_CUST}','safety.sos.trigger_self'),
 ('{INST}','{TB}','{R_B_OPER}','safety.sos.trigger_self');
INSERT INTO tenant_role_revisions
 (installation_id, tenant_id, role_code, template_code, template_version, reason, scope, content_hash, idempotency_key, request_hash, proposed_by, status) VALUES
 ('{INST}','{TA}','site_manager','site_manager',2,'legit','{{}}','h1','k1','rh1','{REVA}','ACTIVE'),
 ('{INST}','{TB}','operator','operator',2,'legit','{{}}','h2','k2','rh2','{REVB}','ACTIVE');
INSERT INTO role_assignments (installation_id, tenant_id, principal_id, role_id, site_id, status, valid_from, valid_until) VALUES
 ('{INST}','{TA}','{PA_OPER}','{R_A_OPER}',NULL,'active',now()-interval '1 day',NULL),
 ('{INST}','{TA}','{PA_SITE}','{R_A_SITE}',NULL,'active',now()-interval '1 day',NULL),
 ('{INST}','{TA}','{PA_CUST}','{R_A_CUST}',NULL,'active',now()-interval '1 day',NULL),
 ('{INST}','{TB}','{PB_OPER}','{R_B_OPER}',NULL,'active',now()-interval '1 day',NULL);
-- SOS 二道門「人裝授權門」真實一筆（供 M4 非空 before/after）：device(asset_id NULL)＋sos_principal_device_grant。
INSERT INTO devices (id, installation_id, tenant_id, device_code, site_id) VALUES ('{DEV_A}','{INST}','{TA}','DEV-A-1','{SITE_A1}');
INSERT INTO sos_principal_device_grants (id, installation_id, tenant_id, principal_id, device_id, created_by, reason) VALUES
 ('{SOSG_A}','{INST}','{TA}','{PA_OPER}','{DEV_A}','{REVA}','既存人裝授權、校正不得動');
""")
        record("seed：4 角色（含正當來源 revision）＋principals＋assignments＋trigger_self grant", rc == 0,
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

        def cap(ctx, pid, tenant_site):
            return run_ctx(ctx, lambda c: SqlRoleRepository(c).has_capability(pid, "safety.sos.trigger_self", tenant_site))

        # 撤前：四角色皆有 trigger_self
        before_cnt = psql_scalar(cn, "SELECT count(*) FROM role_capability_grants WHERE capability_code='safety.sos.trigger_self'")[1]
        record("撤前基準：trigger_self grant 共 4（A oper/A site/A cust/B oper）", before_cnt == "4", "count=%s" % before_cnt)

        # MUTATION（先量放寬判準會選到幾個；證 (c) 承重）：移除 (c) 無來源 → 多選正當
        relaxed = psql_scalar(cn, """SELECT count(*) FROM role_capability_grants g JOIN tenant_roles r ON r.tenant_id=g.tenant_id AND r.id=g.role_id WHERE g.capability_code IN (SELECT DISTINCT capability_code FROM role_template_capabilities) AND r.code IN (SELECT DISTINCT code FROM role_template_versions)""")[1]
        record("MUTATION：放寬判準(移除『無範本來源』)→ 選到 3（A oper＋正當 A site＋B oper，誤傷正當）＝證 (c) 承重外科", relaxed == "3", "relaxed=%s" % relaxed)

        # 撤前擷取：A operator grant 的 created_at（M2 完整還原斷言）＋既存 sos grant 列（M4 二道門 before）
        oper_ca_before = psql_scalar(cn, "SELECT created_at FROM role_capability_grants WHERE tenant_id='%s' AND role_id='%s' AND capability_code='safety.sos.trigger_self'" % (TA, R_A_OPER))[1]
        sos_before = psql_scalar(cn, "SELECT id||'|'||status||'|'||created_at FROM sos_principal_device_grants WHERE id='%s'" % SOSG_A)[1]
        record("撤前：A operator grant 有 created_at（供回滾完整還原斷言）", len(oper_ca_before) > 0, "created_at=%s" % oper_ca_before)

        # ── 執行校正（superuser 呼叫 INVOKER 函式；跨租戶）──
        rc, batch, e = psql_scalar(cn, "SELECT app.correct_0018_misgrants()")
        record("執行 app.correct_0018_misgrants()（快照＋外科撤銷）", rc == 0 and len(batch) == 36, "batch=%s %s" % (batch, e[:80]))

        # DENY 核心：A 自建 operator trigger_self 撤除 → has_capability False
        record("DENY（撤誤授）：A 自建 operator 撤後 has_capability(trigger_self)=False", cap(CTX_A, PA_OPER, SITE_A1) is False)
        # ALLOW：正當 A site_manager 保留 → True；B operator 保留 → True（跨租戶、依來源）
        record("ALLOW（保留正當）：A site_manager(有來源) 撤後仍 True", cap(CTX_A, PA_SITE, SITE_A1) is True)
        record("ISOLATION/ALLOW：B operator(有來源、租戶B) 撤後仍 True（撤銷依來源非租戶、跨租戶正當不誤傷）", cap(CTX_B, PB_OPER, SITE_B1) is True)
        # dependency：非標準 code custom_role 不受撤 → True
        record("dependency：A custom_role(非標準 code) 撤後仍 True（不受撤）", cap(CTX_A, PA_CUST, SITE_A1) is True)

        # 撤後 grant 數＝3；快照 1 筆
        after_cnt = psql_scalar(cn, "SELECT count(*) FROM role_capability_grants WHERE capability_code='safety.sos.trigger_self'")[1]
        snap_cnt = psql_scalar(cn, "SELECT count(*) FROM role_0018_correction_snapshot WHERE correction_batch='%s'" % batch)[1]
        record("撤後：trigger_self grant 剩 3（只撤 A 自建 operator 1 筆）＋快照 1 筆（可回滾）", after_cnt == "3" and snap_cnt == "1",
               "after=%s snap=%s" % (after_cnt, snap_cnt))

        # ── M4 /v1/me（撤後、rollback 前）：撤能力當下角色指派仍在，roles 仍含 'operator'（撤能力≠撤指派）──
        roles_after_revoke = run_ctx(CTX_A, lambda c: SqlRoleRepository(c).roles_for_principal(PA_OPER, [SITE_A1]))
        record("/v1/me（撤後 rollback 前）：A operator roles 仍含 'operator'（撤能力≠撤角色指派）",
               "operator" in roles_after_revoke, "roles=%s" % roles_after_revoke)
        # ── M4 SOS 二道門（撤後、rollback 前）：既存 sos_principal_device_grant 一列未被校正改動（非空 before/after）──
        sos_after = psql_scalar(cn, "SELECT id||'|'||status||'|'||created_at FROM sos_principal_device_grants WHERE id='%s'" % SOSG_A)[1]
        sos_cnt_after = psql_scalar(cn, "SELECT count(*) FROM sos_principal_device_grants")[1]
        record("SOS 二道門（撤後）：既存人裝授權 grant 一列完全未變（人裝門不受能力門校正影響）",
               sos_after == sos_before and sos_before != "" and sos_cnt_after == "1", "before=%s after=%s cnt=%s" % (sos_before, sos_after, sos_cnt_after))

        # ── ROLLBACK：一鍵還原 batch → A operator trigger_self 回復 ──
        rc, nrestore, e = psql_scalar(cn, "SELECT app.rollback_0018_correction('%s')" % batch)
        record("ROLLBACK：rollback_0018_correction(batch) 還原 1 筆", rc == 0 and nrestore == "1", "n=%s %s" % (nrestore, e[:80]))
        record("ROLLBACK 後：A 自建 operator has_capability(trigger_self)=True（可回滾驗證）", cap(CTX_A, PA_OPER, SITE_A1) is True)
        back_cnt = psql_scalar(cn, "SELECT count(*) FROM role_capability_grants WHERE capability_code='safety.sos.trigger_self'")[1]
        record("ROLLBACK 後：trigger_self grant 回 4（完全還原）", back_cnt == "4", "count=%s" % back_cnt)

        # ── M3 ISOLATION（跨租戶拒絕實證）：以租戶 A 情境查租戶 B principal → False（RLS 擋，非僅「B 看自己」）──
        record("ISOLATION（跨租戶拒絕）：A 情境查 B operator principal has_capability → False（RLS 擋跨租戶）",
               cap(CTX_A, PB_OPER, SITE_A1) is False)

        # ── M2 完整還原：rollback 後 A operator grant 的 created_at 須等於撤銷前原值（非 now() 重建）──
        oper_ca_after = psql_scalar(cn, "SELECT created_at FROM role_capability_grants WHERE tenant_id='%s' AND role_id='%s' AND capability_code='safety.sos.trigger_self'" % (TA, R_A_OPER))[1]
        record("ROLLBACK 完整還原（M2）：A operator grant created_at＝撤銷前原值（連原欄位還原、非 now() 重建）",
               oper_ca_after == oper_ca_before and oper_ca_before != "", "before=%s after=%s" % (oper_ca_before, oper_ca_after))
        # ── SOS 二道門（rollback 後再確認）：既存人裝授權 grant 仍 1 列、全程未被動 ──
        sos_final = psql_scalar(cn, "SELECT id||'|'||status||'|'||created_at FROM sos_principal_device_grants WHERE id='%s'" % SOSG_A)[1]
        record("SOS 二道門（全程）：既存人裝授權 grant 一列自始至終未變（校正/回滾只動能力門）", sos_final == sos_before and sos_before != "", "final=%s" % sos_final)

        # ── M5 owner-only 防濫用（故意違規活證）：app_api 執行 correct()/rollback() 必被拒 ──
        from sqlalchemy.exc import DBAPIError  # noqa: E402
        corr_code = None
        try:
            run_ctx(CTX_A, lambda c: c.execute(text("SELECT app.correct_0018_misgrants()")))
            corr_code = "NO-ERROR"
        except DBAPIError as ex:  # noqa: BLE001
            corr_code = getattr(getattr(ex, "orig", None), "pgcode", None) or "DBAPIError"
        record("BLOCKED（owner-only）：app_api 執行 app.correct_0018_misgrants() 被拒（42501 insufficient_privilege）",
               corr_code == "42501", "pgcode=%s" % corr_code)
        rb_code = None
        try:
            run_ctx(CTX_A, lambda c: c.execute(text("SELECT app.rollback_0018_correction(gen_random_uuid())")))
            rb_code = "NO-ERROR"
        except DBAPIError as ex:  # noqa: BLE001
            rb_code = getattr(getattr(ex, "orig", None), "pgcode", None) or "DBAPIError"
        record("BLOCKED（owner-only）：app_api 執行 app.rollback_0018_correction() 被拒（42501）", rb_code == "42501", "pgcode=%s" % rb_code)
        # app_api 嘗試後狀態不變（grant 仍 4）
        after_blocked = psql_scalar(cn, "SELECT count(*) FROM role_capability_grants WHERE capability_code='safety.sos.trigger_self'")[1]
        record("BLOCKED 後：trigger_self grant 仍 4（app_api 無法以函式繞過撤銷、零改動）", after_blocked == "4", "count=%s" % after_blocked)

        # ── Minor：多 batch/重複 rollback/未知 batch 行為 ──
        rc_u, n_unknown, _ = psql_scalar(cn, "SELECT app.rollback_0018_correction(gen_random_uuid())")
        record("Minor：未知 batch rollback → 還原 0 筆（無副作用）", rc_u == 0 and n_unknown == "0", "n=%s" % n_unknown)
        rc_r, n_repeat, _ = psql_scalar(cn, "SELECT app.rollback_0018_correction('%s')" % batch)
        record("Minor：同 batch 重複 rollback → 0 筆（ON CONFLICT 冪等、已還原不重複）", rc_r == 0 and n_repeat == "0", "n=%s" % n_repeat)

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for r in results if r[1]), len(results))
        summary += ("結論：0025 外科校正——撤 A 自建 operator 誤授 trigger_self（無範本來源），正當 A site_manager/B operator、"
                    "非標準 custom_role 一律不撤；撤前落快照、rollback 一鍵還原；撤銷依來源非租戶、跨租戶正當不誤傷；"
                    "只動能力門、未碰 SOS 人裝二道門。測試庫驗證；對正式資料執行須 Wilson「正式執行」另授權。\n")
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-ROLE-0018-HISTORICAL-CORRECTION" / "commands" / "apply-foursided-summary.txt"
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
