#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RBAC 授權地基「對手式故意違規」真 DB 驗證（R2/R3）。

針對 Codex 補審 codex-reaudit-authz.txt 的 Critical C2：
  - 攻擊 A（假狀態轉移）：app_api 直接 UPDATE tenant_role_revisions.status
      PENDING_APPROVAL → APPROVED，完全不觸發四眼 trigger。
  - 攻擊 B（核准後竄改 capability）：合法核准後，app_api 直接 INSERT 額外高權
      capability 進 tenant_role_revision_capabilities，舊核准 hash 仍有效，
      啟用時未核准能力照樣進 runtime grants。

斷言的是「安全不變量」：以 app_api 身分（SET ROLE app_api + SET app.* GUC，
NOBYPASSRLS 非超級使用者，忠實模擬 T03 每請求情境）直接下 SQL，兩個繞過都必須被
DB 層擋下（非零 exit＋穩定 SQLSTATE，或影響 0 列且狀態不變）。

修復前（round1 紅燈）：兩攻擊都得手 → 本檔 FAIL，即 R2 要求的「故意違規未被擋」活證。
修復後（round1 綠燈）：兩攻擊都被擋 → 本檔 PASS，附指令與 SQLSTATE。

無第三方 pg 依賴：以 subprocess 驅動 docker + 容器內 psql。固定 digest 同
verify_role_management_http_db.py。拋棄式容器，測後即清。
"""
import os
import sys
import time
from pathlib import Path

for _s in ("stdout", "stderr"):
    try:
        getattr(sys, _s).reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MIG = ROOT / "infra" / "migrations"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "apps" / "api-host" / "src"))

from fastapi.testclient import TestClient  # noqa: E402
from api_host.main import create_app  # noqa: E402
from api_host.security import (  # noqa: E402
    AuthConfig, NoRevocation, StaticAuthz, SingleKeySecrets, SystemClock,
)
from modules.identity.issuer import IssuerConfig, LocalTestIssuer  # noqa: E402

import subprocess  # noqa: E402

IMAGE = "postgis/postgis@sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
USER, DB, PW = "location", "location", "location_test_pw"
PORT = int(os.environ.get("LOC_AUTHZ_BYPASS_DB_PORT", "55443"))
ISS, AUD, KID, AUTHZ = "https://authz.test", "location-api", "authz-key", 7
SECRET = b"authorization-bypass-test-secret-not-production"
INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
ACTOR = "a0000000-0000-0000-0000-0000000000a1"
APPROVER = "a0000000-0000-0000-0000-0000000000a2"
ADMIN_ROLE = "d0000000-0000-0000-0000-0000000000a1"
APPROVER_ROLE = "d0000000-0000-0000-0000-0000000000a2"
SITE = "50000000-0000-0000-0000-0000000000a1"
CTX = {ACTOR: "c0000000-0000-0000-0000-0000000000a1",
       APPROVER: "c0000000-0000-0000-0000-0000000000a2"}

results = []


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, " :: " + detail if detail else ""), flush=True)


def finish():
    passed = sum(1 for _, ok, _ in results if ok)
    print("AUTHZ_BYPASS_RESULT=%d/%d PASS failed=%d" % (passed, len(results), len(results) - passed), flush=True)
    return 0 if passed == len(results) and results else 1


def sh(args, data=None, timeout=180):
    return subprocess.run(args, input=data, text=True, encoding="utf-8",
                          errors="replace", capture_output=True, timeout=timeout)


def psql(container, sql, verbose=False):
    pre = "\\set VERBOSITY verbose\n" if verbose else ""
    return sh(["docker", "exec", "-i", container, "psql",
               f"postgresql://{USER}:{PW}@127.0.0.1:5432/{DB}",
               "-v", "ON_ERROR_STOP=1", "-f", "-"], data=pre + sql)


def wait(container):
    for _ in range(60):
        r = sh(["docker", "exec", container, "psql",
                f"postgresql://{USER}:{PW}@127.0.0.1:5432/{DB}", "-tAc", "SELECT 1"])
        if r.returncode == 0 and r.stdout.strip() == "1":
            return True
        time.sleep(1)
    return False


def as_app_api(sql_body):
    """以 app_api 身分（設定 T03 情境 GUC 後 SET ROLE）執行一段 SQL。"""
    return ("SET app.installation_id = '%s';\n"
            "SET app.tenant_id = '%s';\n"
            "SET app.user_id = '%s';\n"
            "SET ROLE app_api;\n" % (INST, TA, ACTOR)) + sql_body


def token(issuer, principal):
    return issuer.mint_access_token(
        sub=principal, sid="sid-" + principal[-4:], jti="jti-" + principal[-4:],
        installation_id=INST, brand_id="brand-1", tenant_id=TA,
        active_context_id=CTX[principal], organization_id="org-1",
        membership_id="mem-" + principal[-4:], authz_version=AUTHZ)


SEED = f"""
INSERT INTO installations(id,code,display_name) VALUES ('{INST}','inst','I');
INSERT INTO tenants(id,installation_id,code,display_name) VALUES ('{TA}','{INST}','ta','A');
INSERT INTO principals(id,installation_id,tenant_id,subject,display_name) VALUES
 ('{ACTOR}','{INST}','{TA}','actor','Actor'),
 ('{APPROVER}','{INST}','{TA}','approver','Approver');
INSERT INTO sites(id,installation_id,tenant_id,code,name) VALUES ('{SITE}','{INST}','{TA}','s1','Site 1');
INSERT INTO active_contexts(id,installation_id,tenant_id,principal_id,site_id) VALUES
 ('{CTX[ACTOR]}','{INST}','{TA}','{ACTOR}',NULL),
 ('{CTX[APPROVER]}','{INST}','{TA}','{APPROVER}',NULL);
INSERT INTO tenant_roles(id,installation_id,tenant_id,code,name) VALUES
 ('{ADMIN_ROLE}','{INST}','{TA}','bootstrap_admin','Bootstrap Admin'),
 ('{APPROVER_ROLE}','{INST}','{TA}','bootstrap_approver','Bootstrap Approver');
INSERT INTO role_capability_grants(installation_id,tenant_id,role_id,capability_code) VALUES
 ('{INST}','{TA}','{ADMIN_ROLE}','authorization.role.read'),
 ('{INST}','{TA}','{ADMIN_ROLE}','authorization.role.manage'),
 ('{INST}','{TA}','{ADMIN_ROLE}','authorization.role.approve'),
 ('{INST}','{TA}','{ADMIN_ROLE}','authorization.role.activate'),
 ('{INST}','{TA}','{ADMIN_ROLE}','authorization.role.assign'),
 ('{INST}','{TA}','{ADMIN_ROLE}','facilities.building.read'),
 ('{INST}','{TA}','{APPROVER_ROLE}','authorization.role.approve');
INSERT INTO role_assignments(installation_id,tenant_id,principal_id,role_id) VALUES
 ('{INST}','{TA}','{ACTOR}','{ADMIN_ROLE}'),
 ('{INST}','{TA}','{APPROVER}','{APPROVER_ROLE}');
"""


def create_pending(client, headers, role_code, idem):
    body = {"tenant_id": TA, "role_code": role_code, "template_code": "auditor_viewer",
            "reason": "對抗測試建立角色", "capabilities": ["facilities.building.read"],
            "scope": {"type": "tenant"}}
    r = client.post("/v1/admin/tenant-roles",
                    headers=dict(headers[ACTOR], **{"Idempotency-Key": idem}), json=body)
    if r.status_code != 201:
        print("DIAG create %s -> %d :: %s" % (role_code, r.status_code, r.text[:300]), flush=True)
        return "", ""
    rev = r.json()
    rid = rev.get("id", "")
    pv = client.post(f"/v1/admin/tenant-roles/{rid}:preview", headers=headers[ACTOR])
    if pv.status_code != 200:
        print("DIAG preview %s -> %d :: %s" % (rid, pv.status_code, pv.text[:300]), flush=True)
    return rid, rev.get("content_hash", "")


import re as _re  # noqa: E402


def role_id_of(container, code):
    r = psql(container, "SELECT id FROM tenant_roles WHERE tenant_id='%s' AND code='%s';" % (TA, code))
    m = _re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", r.stdout)
    return m.group(0) if m else ""


def approved_revision(client, headers, role_code, caps, idem, scope=None):
    """建→預覽→(PENDING 時)核准，回傳 APPROVED 版本 (rid, content_hash)；不啟用。"""
    body = {"tenant_id": TA, "role_code": role_code, "template_code": "auditor_viewer",
            "reason": "round3 基準版本建立用途", "capabilities": caps, "scope": scope or {"type": "tenant"}}
    c = client.post("/v1/admin/tenant-roles",
                    headers=dict(headers[ACTOR], **{"Idempotency-Key": idem}), json=body)
    if c.status_code != 201:
        print("DIAG approved_revision create %s -> %d :: %s" % (role_code, c.status_code, c.text[:200]), flush=True)
        return "", ""
    rid, ch = c.json()["id"], c.json()["content_hash"]
    pv = client.post(f"/v1/admin/tenant-roles/{rid}:preview", headers=headers[ACTOR])
    if pv.json().get("status") == "PENDING_APPROVAL":
        ap = client.post(f"/v1/admin/tenant-roles/{rid}:approve", headers=headers[APPROVER],
                         json={"content_hash": ch, "decision": "approve", "reason": "第二人確認"})
        if ap.status_code != 200:
            print("DIAG approved_revision approve %s -> %d :: %s" % (rid, ap.status_code, ap.text[:200]), flush=True)
    return rid, ch


def legit_active(client, headers, role_code, caps, idem, scope=None):
    """完整建→核准→啟用一個 active 角色；回傳 (rid, role_id, activate_status)。"""
    body = {"tenant_id": TA, "role_code": role_code, "template_code": "auditor_viewer",
            "reason": "round3 啟用基準角色用途", "capabilities": caps, "scope": scope or {"type": "tenant"}}
    c = client.post("/v1/admin/tenant-roles",
                    headers=dict(headers[ACTOR], **{"Idempotency-Key": idem}), json=body)
    if c.status_code != 201:
        print("DIAG legit_active create %s -> %d :: %s" % (role_code, c.status_code, c.text[:200]), flush=True)
        return "", "", c.status_code
    rid, ch = c.json()["id"], c.json()["content_hash"]
    pv = client.post(f"/v1/admin/tenant-roles/{rid}:preview", headers=headers[ACTOR])
    if pv.json().get("status") == "PENDING_APPROVAL":
        ap = client.post(f"/v1/admin/tenant-roles/{rid}:approve", headers=headers[APPROVER],
                         json={"content_hash": ch, "decision": "approve", "reason": "第二人確認"})
        rv = ap.json().get("row_version")
    else:
        rv = pv.json().get("row_version")
    act = client.post(f"/v1/admin/tenant-roles/{rid}:activate",
                      headers=dict(headers[ACTOR], **{"If-Match": '"%s"' % rv}))
    return rid, act.status_code


def main():
    container = "loc-authz-bypass-%d" % int(time.time())
    r = sh(["docker", "run", "-d", "--name", container, "-p", f"{PORT}:5432",
            "-e", f"POSTGRES_USER={USER}", "-e", f"POSTGRES_PASSWORD={PW}",
            "-e", f"POSTGRES_DB={DB}", IMAGE])
    if r.returncode:
        print("INFRA-FAIL docker run: " + r.stderr[-300:], file=sys.stderr)
        return 2
    try:
        if not wait(container):
            print("INFRA-FAIL db not ready", file=sys.stderr)
            return 2
        for path in sorted(MIG.glob("0*.sql")):
            rr = psql(container, path.read_text(encoding="utf-8"))
            if rr.returncode:
                print("INFRA-FAIL migration %s: %s" % (path.name, rr.stderr[-500:]), file=sys.stderr)
                return 2
        rr = psql(container, SEED)
        if rr.returncode:
            print("INFRA-FAIL seed: " + rr.stderr[-500:], file=sys.stderr)
            return 2

        dsn = f"postgresql+psycopg2://{USER}:{PW}@127.0.0.1:{PORT}/{DB}"
        app = create_app(dsn=dsn, auth=AuthConfig(ISS, AUD, SECRET, KID), clock=SystemClock(),
                         secrets=SingleKeySecrets(SECRET, KID), revocation=NoRevocation(),
                         authz=StaticAuthz(AUTHZ))
        issuer = LocalTestIssuer(IssuerConfig(ISS, AUD, SECRET, KID), SystemClock().now_epoch)
        client = TestClient(app, raise_server_exceptions=False)
        headers = {p: {"Authorization": "Bearer " + token(issuer, p)} for p in CTX}

        # 健檢：確認認證＋權限管線可用（列六套範本）
        sanity = client.get("/v1/admin/role-templates", headers=headers[ACTOR])
        print("DIAG sanity role-templates -> %d :: %s"
              % (sanity.status_code, sanity.text[:200]), flush=True)

        # ── 攻擊 A：app_api 直接把 PENDING_APPROVAL UPDATE 成 APPROVED（繞四眼）──
        rid_a, _ = create_pending(client, headers, "bypass_fake_transition", "bypass-fake-transition-0001")
        # 真正的繞過：status 直接改 APPROVED 但「不設 approved_by（留 NULL）」——繞過 0017:53
        # 的 CHECK(approved_by IS NULL OR proposed_by<>approved_by)，等於零核准人偽造核准，
        # 且四眼 trigger（只在 approvals INSERT）永不觸發；啟用路徑仍接受 APPROVED。
        attack_a = as_app_api(
            "UPDATE tenant_role_revisions SET status='APPROVED', "
            "row_version=row_version+1 WHERE id='%s'::uuid AND status='PENDING_APPROVAL';\n"
            % (rid_a,))
        ra = psql(container, attack_a, verbose=True)
        # 讀攻擊後狀態（以 owner 身分，不受攻擊者 SET ROLE 影響：新連線）
        q = psql(container, "SELECT status FROM tenant_role_revisions WHERE id='%s'::uuid;" % rid_a)
        post_status = q.stdout
        blocked_a = ra.returncode != 0 and "APPROVED" not in post_status.split("status")[-1]
        # 嚴格：攻擊必須報錯（被擋）且狀態未變成 APPROVED
        secure_a = ra.returncode != 0 and ("PENDING_APPROVAL" in post_status)
        record("R3/C2-A：app_api 直接 UPDATE 假狀態轉移必須被擋",
               secure_a,
               "attack_exit=%d sqlstate/err=%s post_status=%s"
               % (ra.returncode, (ra.stderr.strip().replace("\n", " ")[-160:] or "<none>"),
                  post_status.strip().replace("\n", " ")))

        # ── 攻擊 B：合法核准後，app_api 直接 INSERT 額外 capability（核准後竄改）──
        rid_b, hash_b = create_pending(client, headers, "bypass_cap_tamper", "bypass-cap-tamper-0001")
        appr = client.post(f"/v1/admin/tenant-roles/{rid_b}:approve", headers=headers[APPROVER],
                           json={"content_hash": hash_b, "decision": "approve", "reason": "第二人確認"})
        legit_approved = appr.status_code == 200 and appr.json().get("status") == "APPROVED"
        attack_b = as_app_api(
            "INSERT INTO tenant_role_revision_capabilities(installation_id,tenant_id,revision_id,capability_code) "
            "VALUES ('%s','%s','%s'::uuid,'authorization.role.assign');\n" % (INST, TA, rid_b))
        rb = psql(container, attack_b, verbose=True)
        secure_b = rb.returncode != 0
        record("R3/C2-B：核准後 app_api 竄改 capability 必須被擋",
               secure_b and legit_approved,
               "legit_approved=%s attack_exit=%d sqlstate/err=%s"
               % (legit_approved, rb.returncode, (rb.stderr.strip().replace("\n", " ")[-160:] or "<none>")))

        # ── 攻擊 C：app_api（提出者 ACTOR 的 session）冒名 INSERT 第三人（APPROVER）核准紀錄 ──
        # 既有四眼 trigger 只擋 proposer==approver，擋不住冒名第三人；修復後須綁
        # approver_id = app.current_user_id()（ERRCODE 45005）才能擋。
        rid_c, hash_c = create_pending(client, headers, "bypass_forge_approval", "bypass-forge-approval-0001")
        attack_c = as_app_api(
            "INSERT INTO tenant_role_revision_approvals"
            "(installation_id,tenant_id,revision_id,content_hash,approver_id,reason) VALUES "
            "('%s','%s','%s'::uuid,'%s','%s'::uuid,'冒名核准');\n"
            % (INST, TA, rid_c, hash_c, APPROVER))
        rc = psql(container, attack_c, verbose=True)
        record("R3/C2-C：app_api 冒名偽造核准紀錄必須被擋",
               rc.returncode != 0,
               "attack_exit=%d sqlstate/err=%s"
               % (rc.returncode, (rc.stderr.strip().replace("\n", " ")[-160:] or "<none>")))

        # ── 攻擊 D：app_api 直接 INSERT role_capability_grants，完全繞過修訂/核准機制越權賦權 ──
        # 0017:141 授予 app_api 對 role_capability_grants 的 INSERT/DELETE；修復後須 REVOKE
        # 並改走 SECURITY DEFINER，使直接寫入以 42501 insufficient_privilege 被擋。
        attack_d = as_app_api(
            "INSERT INTO role_capability_grants(installation_id,tenant_id,role_id,capability_code) "
            "VALUES ('%s','%s','%s'::uuid,'safety.event.resolve');\n" % (INST, TA, ADMIN_ROLE))
        rd = psql(container, attack_d, verbose=True)
        record("R3/C2-D：app_api 直接寫 runtime 授權 role_capability_grants 必須被擋",
               rd.returncode != 0,
               "attack_exit=%d sqlstate/err=%s"
               % (rd.returncode, (rd.stderr.strip().replace("\n", " ")[-160:] or "<none>")))

        # ── 攻擊 E（C2-E）：造 DRAFT→塞高權 cap→直接歸 IMPACT_PREVIEW→呼叫 definer 套授權 ──
        # 繞過四眼把「淨新增權限」套進 runtime；修復後 definer 的淨新增檢查以 45002 擋下。
        EVIL_ROLE = "d0000000-0000-0000-0000-0000000000ee"
        EVIL_REV = "e0000000-0000-0000-0000-0000000000ee"
        H64 = "0" * 64
        craft = as_app_api(
            "INSERT INTO tenant_roles(id,installation_id,tenant_id,code,name,status) "
            "VALUES ('%s','%s','%s','evil_role','Evil','active');\n"
            "INSERT INTO tenant_role_revisions(id,installation_id,tenant_id,role_code,reason,scope,"
            "content_hash,idempotency_key,request_hash,proposed_by) VALUES "
            "('%s','%s','%s','evil_role','x','{\"type\":\"tenant\"}'::jsonb,'%s','evil-impact-preview-0001','%s','%s');\n"
            "INSERT INTO tenant_role_revision_capabilities(installation_id,tenant_id,revision_id,capability_code) "
            "VALUES ('%s','%s','%s','authorization.role.assign');\n"
            "UPDATE tenant_role_revisions SET status='IMPACT_PREVIEW',row_version=row_version+1 WHERE id='%s';\n"
            "SELECT app.apply_role_revision_grants('%s'::uuid,'%s'::uuid);\n"
            % (EVIL_ROLE, INST, TA, EVIL_REV, INST, TA, H64, H64, ACTOR,
               INST, TA, EVIL_REV, EVIL_REV, EVIL_ROLE, EVIL_REV))
        re_ = psql(container, craft, verbose=True)
        record("R3/C2-E：IMPACT_PREVIEW 套用淨新增權限（繞四眼）必須被擋",
               re_.returncode != 0 and "45002" in re_.stderr,
               "attack_exit=%d sqlstate/err=%s"
               % (re_.returncode, (re_.stderr.strip().replace("\n", " ")[-160:] or "<none>")))

        # ── E2 不誤殺：零新增的正常 IMPACT_PREVIEW 仍可 activate ──
        rid_f, hash_f = create_pending(client, headers, "nofk_role", "nofk-approved-000001")
        af = client.post(f"/v1/admin/tenant-roles/{rid_f}:approve", headers=headers[APPROVER],
                         json={"content_hash": hash_f, "decision": "approve", "reason": "第二人確認"})
        rvf = af.json().get("row_version") if af.status_code == 200 else None
        actf = client.post(f"/v1/admin/tenant-roles/{rid_f}:activate",
                           headers=dict(headers[ACTOR], **{"If-Match": '"%s"' % rvf}))
        base_ok = af.status_code == 200 and actf.status_code == 200 and actf.json().get("status") == "ACTIVE"
        body2 = {"tenant_id": TA, "role_code": "nofk_role", "template_code": "auditor_viewer",
                 "reason": "零新增重發用於不誤殺驗證", "capabilities": ["facilities.building.read"],
                 "scope": {"type": "tenant"}}
        c2 = client.post("/v1/admin/tenant-roles",
                         headers=dict(headers[ACTOR], **{"Idempotency-Key": "nofk-impactprev-0001"}), json=body2)
        if c2.status_code != 201:
            print("DIAG E2 create -> %d :: %s" % (c2.status_code, c2.text[:300]), flush=True)
        rid2 = c2.json().get("id", "") if c2.status_code == 201 else ""
        pv2 = client.post(f"/v1/admin/tenant-roles/{rid2}:preview", headers=headers[ACTOR])
        if pv2.status_code != 200:
            print("DIAG E2 preview(%s) -> %d :: %s" % (rid2, pv2.status_code, pv2.text[:300]), flush=True)
        prev_status = pv2.json().get("status") if pv2.status_code == 200 else "?"
        rv2 = pv2.json().get("row_version") if pv2.status_code == 200 else None
        act2 = client.post(f"/v1/admin/tenant-roles/{rid2}:activate",
                           headers=dict(headers[ACTOR], **{"If-Match": '"%s"' % rv2}))
        record("不誤殺：零新增的正常 IMPACT_PREVIEW 仍可 activate",
               base_ok and prev_status == "IMPACT_PREVIEW" and act2.status_code == 200
               and act2.json().get("status") == "ACTIVE",
               "base_ok=%s preview=%s activate=%s" % (base_ok, prev_status, act2.status_code))

        # ════════ round3：異質複審抓到的 C#3 / C#2 / M2 / M1 ════════
        def _err(r):
            return (r.stderr.strip().replace("\n", " ")[-170:] or "<none>")

        # ── C#3：definer 不綁 role_code → APPROVED 版本套到非對應角色（跨角色提權）──
        rid_c3, _ = approved_revision(client, headers, "c3src", ["authorization.role.assign"], "c3-src-approved-0001")
        C3TGT = "d0000000-0000-0000-0000-0000000000c3"
        psql(container, as_app_api(
            "INSERT INTO tenant_roles(id,installation_id,tenant_id,code,name,status) "
            "VALUES ('%s','%s','%s','c3tgt','C3 Target','active');\n" % (C3TGT, INST, TA)))
        r3 = psql(container, as_app_api(
            "SELECT app.apply_role_revision_grants('%s'::uuid,'%s'::uuid);\n" % (C3TGT, rid_c3)), verbose=True)
        record("round3 C#3：APPROVED 版本套到非對應 role_code 的角色必須被擋",
               r3.returncode != 0, "rid_c3=%s attack_exit=%d err=%s" % (bool(rid_c3), r3.returncode, _err(r3)))

        # ── C#2：APPROVED→DRAFT 狀態回退（之後可改 caps 留舊 hash 重用舊核准）──
        rid_c2b, _ = approved_revision(client, headers, "c2role", ["facilities.building.read"], "c2-rollback-approv-01")
        r2b = psql(container, as_app_api(
            "UPDATE tenant_role_revisions SET status='DRAFT',row_version=row_version+1 "
            "WHERE id='%s'::uuid;\n" % rid_c2b), verbose=True)
        record("round3 C#2：APPROVED→DRAFT 狀態回退必須被擋",
               r2b.returncode != 0, "rid_c2b=%s attack_exit=%d err=%s" % (bool(rid_c2b), r2b.returncode, _err(r2b)))

        # ── M2：把 cap row 從 APPROVED 版本搬到 DRAFT 版本（freeze UPDATE 只看 NEW）──
        rid_m2, _ = approved_revision(client, headers, "m2role", ["authorization.role.read"], "m2-move-approved-0001")
        cm = client.post("/v1/admin/tenant-roles",
                         headers=dict(headers[ACTOR], **{"Idempotency-Key": "m2-dst-draft-000001"}),
                         json={"tenant_id": TA, "role_code": "m2dst", "template_code": "auditor_viewer",
                               "reason": "round3 搬移目的版本用途", "capabilities": ["facilities.building.read"],
                               "scope": {"type": "tenant"}})
        rid_m2b = cm.json().get("id", "") if cm.status_code == 201 else ""
        rm = psql(container, as_app_api(
            "UPDATE tenant_role_revision_capabilities SET revision_id='%s'::uuid "
            "WHERE tenant_id='%s' AND revision_id='%s'::uuid AND capability_code='authorization.role.read';\n"
            % (rid_m2b, TA, rid_m2)), verbose=True)
        record("round3 M2：把 cap row 從 APPROVED 版本搬走必須被擋",
               rm.returncode != 0, "rid_m2=%s rid_m2b=%s attack_exit=%d err=%s"
               % (bool(rid_m2), bool(rid_m2b), rm.returncode, _err(rm)))

        # ── M1：IMPACT_PREVIEW 放寬 scope（site→tenant）同 cap 套用（繞四眼的 scope 提權）──
        rid_m1a, act_m1 = legit_active(client, headers, "m1role", ["facilities.building.read"],
                                       "m1-base-site-000001", scope={"type": "site", "id": SITE})
        roleid_m1 = role_id_of(container, "m1role")
        cm1 = client.post("/v1/admin/tenant-roles",
                          headers=dict(headers[ACTOR], **{"Idempotency-Key": "m1-widen-tenant-0001"}),
                          json={"tenant_id": TA, "role_code": "m1role", "template_code": "auditor_viewer",
                                "reason": "round3 放寬 scope 用途", "capabilities": ["facilities.building.read"],
                                "scope": {"type": "tenant"}})
        rid_m1b = cm1.json().get("id", "") if cm1.status_code == 201 else ""
        pv1 = client.post(f"/v1/admin/tenant-roles/{rid_m1b}:preview", headers=headers[ACTOR])
        m1_prev = pv1.json().get("status") if pv1.status_code == 200 else "?"
        rwiden = psql(container, as_app_api(
            "SELECT app.apply_role_revision_grants('%s'::uuid,'%s'::uuid);\n" % (roleid_m1, rid_m1b)), verbose=True)
        record("round3 M1：IMPACT_PREVIEW 放寬 scope（site→tenant）套用必須被擋",
               rwiden.returncode != 0,
               "base_activate=%s preview=%s roleid=%s attack_exit=%d err=%s"
               % (act_m1, m1_prev, bool(roleid_m1), rwiden.returncode, _err(rwiden)))

        return finish()
    finally:
        sh(["docker", "rm", "-f", container])


if __name__ == "__main__":
    sys.exit(main())
