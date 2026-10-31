#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T09B slice 2/3：安全事件垂直切片 HTTP＋真機 adapter 端到端承重（FastAPI TestClient + 真庫）。

比照 verify_positioning_http_db.py：固定 digest 容器、套 0001-00NN、seed 兩租戶，TestClient 實跑
HTTP Bearer→auth→per-request SET LOCAL app.*→FORCE RLS→SqlSafetyStore→契約回應。
走 main.py 正式接線：create_app 內已掛 safety 路由（下方以 assert `/v1/sos-events` 存在確認正式整合入口，非自行註冊）。

承重（對齊 safety.yaml 契約 + 0005 不變量）：
- POST /v1/sos-events：填 client_event_id/device_id/trigger_source/triggered_at/payload_hash → 201 SosServerReceipt
  （sos_event_id/server_receipt_id/server_received_at/human_acknowledged=false/aggregate_version=1）；只 INSERT 一列 open。
- GET /v1/safety-events：空→0 筆；建立後→1 筆 open；event_type=sos。
- GET /v1/safety-events/{id}：SafetyEventDetail（id/status/severity/server_received_at/aggregate_version/evidence_summary/transitions）。
- 租戶隔離（RLS）：B 看不到 A 的事件。
- 401 無 token；403 device/asset 不在情境（含內部直呼跨站 device/asset→SiteScopeDenied）；403 site（A 查 B 的 site）。
- SOS 冪等（blueprint/08）：SAFE-SOS-001 同 client_event_id＋同 payload_hash 重送（10 次）→每次回原 receipt、DB count=1；
  SAFE-SOS-002 同 client_event_id＋異 payload_hash → 409 SOS_IDEMPOTENCY_CONFLICT。
- 驗證不觸發紅線：建立後 sos_transmissions / safety_escalation_steps 皆 0 列。
- 人工處理：acknowledge → start-response → confirm（只分類）；resolve 已停用（回 403 SAFETY_RESOLVE_NOT_ENABLED，Wilson D-resolve=A 紅線、不進不可逆終態）；權限、版本、冪等與歷史均落真庫。

退出碼：全 PASS=0；任一 FAIL 或基礎設施問題=非零（fail-closed）。
"""
import base64
import os
import subprocess
import sys
import time
import uuid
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
sys.path.insert(0, str(PLATFORM_ROOT / "apps" / "api-host" / "src"))

from fastapi.testclient import TestClient  # noqa: E402

from sqlalchemy import text  # noqa: E402

from api_host import db  # noqa: E402
from api_host.main import create_app  # noqa: E402
from api_host.security import AuthConfig, NoRevocation, SingleKeySecrets, StaticAuthz, SystemClock  # noqa: E402
from modules.identity.issuer import IssuerConfig, LocalTestIssuer  # noqa: E402
from modules.authorization.domain import PermissionDenied  # noqa: E402
from modules.safety.adapters.sql import SqlSafetyStore  # noqa: E402
from modules.safety.api import ContextScopeDenied, DuplicateOpenEvent, SiteScopeDenied  # noqa: E402
from modules.safety.application import create_sos_event, _replay_or_conflict  # noqa: E402
from modules.safety.domain import build_event  # noqa: E402
from scripts.evidence_output import EvidencePublishError, publish_evidence_text  # noqa: E402

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"
HOST_PORT = int(os.environ.get("LOC_DB_PORT", "55439"))

ISS = "https://local-test-issuer.location.test"
AUD = "location-api"
SECRET = b"t09b-http-local-test-issuer-hs256-secret-DO-NOT-USE-IN-PROD"
KID = "t09b-http-test-key-1"
AUTHZ = 7

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
PA = "a0000000-0000-0000-0000-0000000000a1"
PB = "b0000000-0000-0000-0000-0000000000b1"
SITE_A1 = "50000000-0000-0000-0000-0000000000a1"
SITE_A2 = "50000000-0000-0000-0000-0000000000a2"
SITE_B1 = "50000000-0000-0000-0000-0000000000b1"
DEV_A = "d9000000-0000-0000-0000-0000000000a1"
DEV_A2 = "d9000000-0000-0000-0000-0000000000a2"
DEV_B = "d9000000-0000-0000-0000-0000000000b1"
CTX_A = "c0000000-0000-0000-0000-0000000a0001"
CTX_B = "c0000000-0000-0000-0000-0000000b0001"
# site-scoped 情境（principal A2，active_context 綁 SITE_A1）：只應看見 SITE_A1，看不到 SITE_A2（Major#1 負向）。
PA2 = "a0000000-0000-0000-0000-0000000000a2"
CTX_A2 = "c0000000-0000-0000-0000-0000000a0002"
PA3 = "a0000000-0000-0000-0000-0000000000a3"  # 有人裝 grant、但無角色能力
CTX_A3 = "c0000000-0000-0000-0000-0000000a0003"
ROLE_A = "e1000000-0000-0000-0000-0000000000a1"
ROLE_B = "e1000000-0000-0000-0000-0000000000b1"
ASSET_A1 = "a7000000-0000-0000-0000-0000000000a1"  # 租戶 A、SITE_A1（在 A2 情境）
ASSET_A2 = "a7000000-0000-0000-0000-0000000000a2"  # 租戶 A、SITE_A2（A2 情境外，跨 site asset 負向）

results = []


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (" :: " + detail) if detail else ""), flush=True)


def sh(args, data=None, timeout=120):
    r = subprocess.run(args, input=data, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode, (r.stdout or ""), (r.stderr or "")


def psql_script(cn, body):
    return sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-v", "ON_ERROR_STOP=1", "-f", "-"], data=body)


def run_as_api(cn, set_local, tail):
    full = "SET ROLE app_api; BEGIN; %s %s COMMIT;" % (set_local, tail)
    return sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-q", "-v", "ON_ERROR_STOP=1", "-tAc", full])


def last(s):
    xs = [x for x in s.strip().splitlines() if x.strip() != ""]
    return xs[-1] if xs else ""


def wait_ready(cn, tries=60):
    for _ in range(tries):
        rc, out, _ = sh(["docker", "exec", cn, "psql", "postgresql://%s:%s@127.0.0.1:5432/%s" % (PGUSER, PGPW, PGDB), "-tAc", "SELECT 1"])
        if rc == 0 and out.strip() == "1":
            return True
        time.sleep(1)
    return False


def tok(issuer, sub, ctx, tenant):
    return issuer.mint_access_token(sub=sub, sid="s-" + ctx[-6:], jti="j-" + ctx[-6:], installation_id=INST,
                                    brand_id="brand-1", tenant_id=tenant, active_context_id=ctx,
                                    organization_id="org-1", membership_id="mem-" + sub[:6], authz_version=AUTHZ)


def h64():
    return "a" * 64


def sos_body(device_id, *, client_event_id=None, trigger="app_button"):
    return {
        "client_event_id": client_event_id or str(uuid.uuid4()),
        "device_id": device_id, "trigger_source": trigger,
        "triggered_at": "2026-10-24T09:00:00+00:00", "payload_hash": h64(),
    }


def main():
    mutation_authorize_all = "--mutation-authorize-all" in sys.argv
    dependency_without_0018 = "--dependency-without-0018" in sys.argv
    mutation_transition_authorize_all = "--mutation-transition-authorize-all" in sys.argv
    dependency_without_0019 = "--dependency-without-0019" in sys.argv
    dependency_without_0026 = "--dependency-without-0026" in sys.argv
    mutation_qualification_allow_all = "--mutation-qualification-allow-all" in sys.argv
    no_summary_write = "--no-summary-write" in sys.argv
    upgrade_bootstrap = "--upgrade-bootstrap" in sys.argv
    cn = "loc-t09b-http-%d" % int(time.time())
    rc, _, err = sh(["docker", "run", "-d", "--name", cn, "-p", "%d:5432" % HOST_PORT,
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

        files = sorted(MIG_DIR.glob("0*.sql"))
        if upgrade_bootstrap:
            before_0018 = [f for f in files if f.name != "0018_safety_trigger_authorization.sql"]
            for f in before_0018:
                rc, _, e = psql_script(cn, f.read_text(encoding="utf-8"))
                if rc != 0:
                    print("INFRA-FAIL upgrade migration %s: %s" % (f.name, e[-200:]), file=sys.stderr)
                    return 2
            rc_seed, _, e_seed = psql_script(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','upgrade-inst','Upgrade');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES ('{TA}','{INST}','upgrade-a','Upgrade A');
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name) VALUES ('{PA}','{INST}','{TA}','upgrade-admin','Upgrade Admin');
INSERT INTO tenant_roles (id, installation_id, tenant_id, code, name) VALUES ('{ROLE_A}','{INST}','{TA}','tenant_admin','Existing Tenant Admin');
""")
            if rc_seed != 0:
                print("INFRA-FAIL upgrade seed: %s" % e_seed[-200:], file=sys.stderr)
                return 2
            migration_0018 = next(f for f in files if f.name == "0018_safety_trigger_authorization.sql")
            rc_up, _, e_up = psql_script(cn, migration_0018.read_text(encoding="utf-8"))
            if rc_up != 0:
                print("INFRA-FAIL 0018 upgrade: %s" % e_up[-300:], file=sys.stderr)
                return 2
            rc_q, out_q, e_q = psql_script(cn, f"""
SELECT count(*) FROM role_capability_grants
 WHERE tenant_id='{TA}' AND role_id='{ROLE_A}' AND capability_code='safety.sos.trigger_self';
SELECT count(*) FROM role_template_versions WHERE version=2;
""")
            values = [x.strip() for x in out_q.splitlines() if x.strip().isdigit()]
            ok_upgrade = rc_q == 0 and values[-2:] == ["1", "6"]
            print("UPGRADE_BOOTSTRAP=%s grant=%s templates_v2=%s %s" %
                  ("PASS" if ok_upgrade else "FAIL", values[-2] if len(values) >= 2 else "?",
                   values[-1] if values else "?", e_q[-120:]), flush=True)
            return 0 if ok_upgrade else 1
        if dependency_without_0018:
            files = [f for f in files if f.name != "0018_safety_trigger_authorization.sql"]
        if dependency_without_0019:
            files = [f for f in files if f.name != "0019_safety_event_transitions.sql"]
        if dependency_without_0026:
            files = [f for f in files if f.name != "0026_safety_confirmation_qualification.sql"]
        for f in files:
            rc, _, e = psql_script(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                print("INFRA-FAIL migration %s: %s" % (f.name, e[-200:]), file=sys.stderr)
                return 2
        record("migration 全套乾淨套用", True, "%d 檔" % len(files))
        if dependency_without_0018:
            rc_dep, out_dep, _ = psql_script(cn, "SELECT to_regclass('public.sos_principal_device_grants');")
            missing = rc_dep == 0 and "sos_principal_device_grants" not in out_dep
            print("DEPENDENCY_FIXTURE=EXPECTED_FAIL missing_0018=%s" % missing, flush=True)
            return 21 if missing else 1
        if dependency_without_0019:
            rc_dep, out_dep, _ = psql_script(cn, "SELECT to_regclass('public.safety_event_transitions');")
            missing = rc_dep == 0 and "safety_event_transitions" not in out_dep
            print("DEPENDENCY_FIXTURE=EXPECTED_FAIL missing_0019=%s" % missing, flush=True)
            return 21 if missing else 1
        if dependency_without_0026:
            rc_dep, out_dep, _ = psql_script(cn, "SELECT to_regclass('public.safety_confirmation_qualifications');")
            missing = rc_dep == 0 and "safety_confirmation_qualifications" not in out_dep
            print("DEPENDENCY_FIXTURE=EXPECTED_FAIL missing_0026=%s" % missing, flush=True)
            return 21 if missing else 1

        rc, _, e = psql_script(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES ('{TA}','{INST}','tA','A'),('{TB}','{INST}','tB','B');
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name) VALUES ('{PA}','{INST}','{TA}','sub-A','Alice'),('{PB}','{INST}','{TB}','sub-B','Bob'),('{PA2}','{INST}','{TA}','sub-A2','Alice2'),('{PA3}','{INST}','{TA}','sub-A3','Alice3');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES ('{SITE_A1}','{INST}','{TA}','sA1','SA1'),('{SITE_A2}','{INST}','{TA}','sA2','SA2'),('{SITE_B1}','{INST}','{TB}','sB1','SB1');
INSERT INTO active_contexts (id, installation_id, tenant_id, principal_id, site_id) VALUES ('{CTX_A}','{INST}','{TA}','{PA}',NULL),('{CTX_B}','{INST}','{TB}','{PB}',NULL),('{CTX_A2}','{INST}','{TA}','{PA2}','{SITE_A1}'),('{CTX_A3}','{INST}','{TA}','{PA3}','{SITE_A1}');
INSERT INTO devices (id, installation_id, tenant_id, site_id, device_code) VALUES ('{DEV_A}','{INST}','{TA}','{SITE_A1}','SN-A'),('{DEV_A2}','{INST}','{TA}','{SITE_A2}','SN-A2'),('{DEV_B}','{INST}','{TB}','{SITE_B1}','SN-B');
INSERT INTO assets (id, installation_id, tenant_id, site_id, asset_code, name, asset_type) VALUES ('{ASSET_A1}','{INST}','{TA}','{SITE_A1}','AA1','AA1','equipment'),('{ASSET_A2}','{INST}','{TA}','{SITE_A2}','AA2','AA2','equipment');
INSERT INTO tenant_roles (id, installation_id, tenant_id, code, name) VALUES ('{ROLE_A}','{INST}','{TA}','sos-self','SOS Self'),('{ROLE_B}','{INST}','{TB}','sos-self','SOS Self');
INSERT INTO role_capability_grants (installation_id, tenant_id, role_id, capability_code) VALUES
  ('{INST}','{TA}','{ROLE_A}','safety.sos.trigger_self'),
  ('{INST}','{TA}','{ROLE_A}','safety.event.acknowledge'),
  ('{INST}','{TA}','{ROLE_A}','safety.event.start_response'),
  ('{INST}','{TA}','{ROLE_A}','safety.event.confirm'),
  ('{INST}','{TA}','{ROLE_A}','safety.event.resolve'),
  ('{INST}','{TB}','{ROLE_B}','safety.sos.trigger_self');
INSERT INTO role_assignments (installation_id, tenant_id, principal_id, role_id, site_id) VALUES
  ('{INST}','{TA}','{PA}','{ROLE_A}',NULL),('{INST}','{TA}','{PA2}','{ROLE_A}','{SITE_A1}'),('{INST}','{TB}','{PB}','{ROLE_B}',NULL);
INSERT INTO sos_principal_device_grants (installation_id, tenant_id, principal_id, device_id, created_by, reason) VALUES
  ('{INST}','{TA}','{PA}','{DEV_A}','{PA}','本人使用'),('{INST}','{TA}','{PA}','{DEV_A2}','{PA}','本人使用'),
  ('{INST}','{TB}','{PB}','{DEV_B}','{PB}','本人使用'),('{INST}','{TA}','{PA3}','{DEV_A}','{PA}','測試：有 grant 無角色');
INSERT INTO device_capabilities (installation_id, tenant_id, device_id, capability_code, status, source, verified_at, verified_by)
  VALUES ('{INST}','{TA}','{DEV_A}','motion.accelerometer','verified','provisioning',now(),'{PA}');
""")
        record("seed 兩租戶 sites/principals/active_contexts/devices", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        dsn = "postgresql+psycopg2://%s:%s@127.0.0.1:%d/%s" % (PGUSER, PGPW, HOST_PORT, PGDB)
        common = dict(auth=AuthConfig(iss=ISS, aud=AUD, secret=SECRET, kid=KID), clock=SystemClock(),
                      secrets=SingleKeySecrets(SECRET, KID), revocation=NoRevocation(), authz=StaticAuthz(AUTHZ))
        # main.py 已於 create_app 內掛載 safety 路由（PLATFORM-T09B slice 2/3 正式接線）；此處走正式路徑、不自行重掛。
        app = create_app(dsn=dsn, **common)
        if mutation_authorize_all:
            # 故意拔掉核心守衛：本模式必須讓安全負向案例失敗，證明測試真的承重。
            SqlSafetyStore.sos_trigger_authorized = lambda self, principal_id, device_id, trigger_source: True
        if mutation_transition_authorize_all:
            # 故意拔掉事件處理 capability 守衛；正常 DENY 必須轉紅，證明權限測試承重。
            SqlSafetyStore.has_capability = lambda self, principal_id, capability_code, site_id: True
        if mutation_qualification_allow_all:
            # 故意拔掉第二道資格閘；「只有 capability、沒有資格」案例必須轉紅。
            SqlSafetyStore.is_confirm_qualified = lambda self, principal_id, site_id: True
        assert any(getattr(r, "path", "") == "/v1/sos-events" for r in app.routes), "safety 路由未由 main.py 掛載"

        issuer = LocalTestIssuer(IssuerConfig(iss=ISS, aud=AUD, secret=SECRET, kid=KID), now_epoch=SystemClock().now_epoch)
        client = TestClient(app, raise_server_exceptions=False)
        AH = {"Authorization": "Bearer " + tok(issuer, PA, CTX_A, TA)}
        BH = {"Authorization": "Bearer " + tok(issuer, PB, CTX_B, TB)}
        A3H = {"Authorization": "Bearer " + tok(issuer, PA3, CTX_A3, TA)}
        IK = {"Idempotency-Key": "idem-" + uuid.uuid4().hex}

        def cnt(where, tenant=TA):
            ctx = "SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s';" % (INST, tenant)
            _, out, _ = run_as_api(cn, ctx, "SELECT count(*) FROM %s;" % where)
            return last(out)

        # ── 空列表 ──
        r = client.get("/v1/safety-events", headers=AH)
        record("ALLOW 空列表 → 200、0 筆", r.status_code == 200 and (r.json().get("items") or []) == [], "status=%s" % r.status_code)

        # ── 建立 SOS ──
        ce1 = str(uuid.uuid4())
        r = client.post("/v1/sos-events", headers={**AH, **IK}, json=sos_body(DEV_A, client_event_id=ce1))
        j = r.json() if r.status_code == 201 else {}
        recpt_ok = (r.status_code == 201 and j.get("sos_event_id") == ce1 and j.get("human_acknowledged") is False
                    and j.get("aggregate_version") == 1 and bool(j.get("server_receipt_id")) and bool(j.get("server_received_at")))
        record("ALLOW POST /v1/sos-events → 201 SosServerReceipt（event_id/receipt/human_ack=false/v1）", recpt_ok,
               "status=%s j=%s" % (r.status_code, {k: j.get(k) for k in ("sos_event_id", "human_acknowledged", "aggregate_version")}))
        orig_receipt_id = j.get("server_receipt_id")
        record("只 INSERT safety_events 一列（DB count=1）", cnt("safety_events WHERE id='%s'" % ce1) == "1")
        record("紅線未觸發：sos_transmissions 0 列", cnt("sos_transmissions") == "0")
        record("紅線未觸發：safety_escalation_steps 0 列", cnt("safety_escalation_steps") == "0")

        # ── 列表看到 ──
        r = client.get("/v1/safety-events", headers=AH)
        it = (r.json().get("items") or [])
        record("ALLOW 列表 → 1 筆 open sos", r.status_code == 200 and len(it) == 1 and it[0].get("event_type") == "sos"
               and it[0].get("status") == "open", "n=%d" % len(it))

        # ── 詳情 ──
        r = client.get("/v1/safety-events/%s" % ce1, headers=AH)
        d = r.json() if r.status_code == 200 else {}
        detail_ok = (r.status_code == 200 and d.get("id") == ce1 and d.get("status") == "open"
                     and d.get("severity") == "critical" and bool(d.get("server_received_at"))
                     and d.get("aggregate_version") == 1 and isinstance(d.get("evidence_summary"), dict)
                     and isinstance(d.get("transitions"), list))
        record("ALLOW 詳情 → SafetyEventDetail（id/status/severity/server_received_at/v1/evidence_summary/transitions）",
               detail_ok, "status=%s" % r.status_code)

        # ── SAFE-SOS-001：同 client_event_id ＋同 payload_hash 重送 10 次（blueprint/08）→每次回原 receipt、非 409、DB count=1 ──
        replay_ok, same_all = True, True
        for _ in range(10):
            r = client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex},
                            json=sos_body(DEV_A, client_event_id=ce1))  # sos_body payload_hash 恆為 'a'*64＝同 hash
            jr = r.json() if r.status_code in (200, 201) else {}
            if r.status_code not in (200, 201) or jr.get("sos_event_id") != ce1:
                replay_ok = False
            if jr.get("server_receipt_id") != orig_receipt_id:
                same_all = False
        record("SAFE-SOS-001：同 client_event_id＋同 payload_hash 重送 10 次 → 每次回原 server receipt（冪等、非 409）",
               replay_ok and same_all, "replay_ok=%s same_receipt_all=%s" % (replay_ok, same_all))
        record("SAFE-SOS-001：10 次冪等重放未新增任何列（DB 仍 count=1）", cnt("safety_events WHERE dedupe_key='%s'" % ce1) == "1",
               "count=" + cnt("safety_events WHERE dedupe_key='%s'" % ce1))
        # ── SAFE-SOS-002：同 client_event_id ＋不同 payload_hash → 409 SOS_IDEMPOTENCY_CONFLICT ──
        body_diff = sos_body(DEV_A, client_event_id=ce1); body_diff["payload_hash"] = "b" * 64
        r = client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex}, json=body_diff)
        record("SAFE-SOS-002：同 client_event_id＋不同 payload_hash → 409 SOS_IDEMPOTENCY_CONFLICT",
               r.status_code == 409 and (r.json() or {}).get("code") == "SOS_IDEMPOTENCY_CONFLICT",
               "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))

        # ── auto_fall→auto_rule 映射 ──
        ce2 = str(uuid.uuid4())
        r = client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex},
                        json=sos_body(DEV_A, client_event_id=ce2, trigger="auto_fall"))
        r2 = client.get("/v1/safety-events/%s" % ce2, headers=AH)
        record("ALLOW trigger_source auto_fall → 持久化/回應 auto_rule（§9.1 凍結映射）",
               r.status_code == 201 and r2.status_code == 200 and r2.json().get("trigger_source") == "auto_rule",
               "trig=%s" % (r2.json() or {}).get("trigger_source"))

        # ── 安全事件人工處理完整流程（不觸發任何外部通知）──
        ce_tr = str(uuid.uuid4())
        r = client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex},
                        json=sos_body(DEV_A, client_event_id=ce_tr))
        record("TRANSITION 前置：建立獨立 open 事件", r.status_code == 201, "status=%s" % r.status_code)

        reason = {"reason_code": "dispatch_seen", "note": "值班人員已看到事件"}
        r = client.post("/v1/safety-events/%s:acknowledge" % ce_tr,
                        headers={**AH, "Idempotency-Key": "ack-missing-ifmatch"}, json=reason)
        record("DENY 人工接案缺 If-Match → 400", r.status_code == 400, "status=%s" % r.status_code)

        r = client.post("/v1/safety-events/%s:acknowledge" % ce_tr,
                        headers={**A3H, "Idempotency-Key": "ack-no-capability", "If-Match": '"1"'}, json=reason)
        no_cap_body = (r.json() if "json" in r.headers.get("content-type", "").lower() else {})
        record("DENY 無 safety.event.acknowledge 權限 → 403 PERMISSION_DENIED",
               r.status_code == 403
               and r.headers.get("content-type", "").lower().startswith("application/problem+json")
               and no_cap_body.get("code") == "PERMISSION_DENIED",
               "status=%s body=%s" % (r.status_code, no_cap_body))

        r = client.post("/v1/safety-events/%s:acknowledge" % ce_tr,
                        headers={**BH, "Idempotency-Key": "ack-cross-tenant", "If-Match": '"1"'}, json=reason)
        record("DENY 跨租戶處理事件 → 404（不洩漏）", r.status_code == 404, "status=%s" % r.status_code)

        ack_key = "ack-" + uuid.uuid4().hex
        ack_headers = {**AH, "Idempotency-Key": ack_key, "If-Match": '"1"'}
        r = client.post("/v1/safety-events/%s:acknowledge" % ce_tr, headers=ack_headers, json=reason)
        ack_snapshot = r.json() if r.status_code == 200 else {}
        record("ALLOW open → acknowledged（v2＋真人確認時間）",
               r.status_code == 200 and ack_snapshot.get("status") == "acknowledged"
               and ack_snapshot.get("aggregate_version") == 2 and ack_snapshot.get("acknowledged_at"),
               "status=%s body=%s" % (r.status_code, ack_snapshot))

        r = client.post("/v1/safety-events/%s:acknowledge" % ce_tr, headers=ack_headers,
                        json={"reason_code": "changed_reason", "note": "不同內容"})
        record("DENY 同冪等鍵不同內容 → 409 IDEMPOTENCY_PAYLOAD_MISMATCH",
               r.status_code == 409 and (r.json() or {}).get("code") == "IDEMPOTENCY_PAYLOAD_MISMATCH",
               "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))

        r = client.post("/v1/safety-events/%s:start-response" % ce_tr,
                        headers={**AH, "Idempotency-Key": "start-stale-version", "If-Match": '"1"'},
                        json={"reason_code": "dispatch_start", "note": "開始處理"})
        record("DENY 舊版本 If-Match → 412 AGGREGATE_VERSION_CONFLICT",
               r.status_code == 412 and (r.json() or {}).get("code") == "AGGREGATE_VERSION_CONFLICT",
               "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))

        r = client.post("/v1/safety-events/%s:start-response" % ce_tr,
                        headers={**AH, "Idempotency-Key": "start-" + uuid.uuid4().hex, "If-Match": '"2"'},
                        json={"reason_code": "dispatch_start", "note": "開始處理"})
        record("ALLOW acknowledged → in_progress（v3）",
               r.status_code == 200 and r.json().get("status") == "in_progress"
               and r.json().get("aggregate_version") == 3, "status=%s" % r.status_code)

        confirm_body = {"classification": "human_confirmed", "reason_code": "onsite_checked",
                        "note": "現場人員已確認；分類不是醫療診斷"}
        r = client.post("/v1/safety-events/%s:confirm" % ce_tr,
                        headers={**AH, "Idempotency-Key": "confirm-" + uuid.uuid4().hex, "If-Match": '"3"'},
                        json=confirm_body)
        confirm_denied_body = (r.json() if "json" in r.headers.get("content-type", "").lower() else {})
        record("DENY 只有 safety.event.confirm capability、沒有有效資格 → 403",
               r.status_code == 403
               and r.headers.get("content-type", "").lower().startswith("application/problem+json")
               and confirm_denied_body.get("code") == "PERMISSION_DENIED",
               "status=%s body=%s" % (r.status_code, confirm_denied_body))

        rc_qual, _, err_qual = psql_script(cn, f"""
INSERT INTO safety_confirmation_qualifications
  (installation_id,tenant_id,principal_id,site_id,qualification_code,status,approved_by,reason)
VALUES ('{INST}','{TA}','{PA}','{SITE_A1}','safety_event_confirmation','active','{PA}','測試資格：現場安全事件分類');
""")
        record("前置：建立獨立於角色 capability 的有效確認資格", rc_qual == 0,
               err_qual[-120:] if rc_qual else "")
        r = client.post("/v1/safety-events/%s:confirm" % ce_tr,
                        headers={**AH, "Idempotency-Key": "confirm-qualified-" + uuid.uuid4().hex,
                                 "If-Match": '"3"'}, json=confirm_body)
        record("ALLOW 人工分類保留 in_progress、不自動結案（v4）",
               r.status_code == 200 and r.json().get("status") == "in_progress"
               and r.json().get("aggregate_version") == 4, "status=%s" % r.status_code)

        # 🔴 resolve 已停用（Wilson 2026-10-27 裁 D-resolve=A；resolve=真人安全最終決策紅線）→ 403 SAFETY_RESOLVE_NOT_ENABLED。
        r = client.post("/v1/safety-events/%s:resolve" % ce_tr,
                        headers={**AH, "Idempotency-Key": "resolve-" + uuid.uuid4().hex, "If-Match": '"4"'},
                        json={"resolution_code": "handled", "note": "處理完成；此結案不代表醫療結果"})
        record("🔴 Critical：resolve 入口已停用 → 403 SAFETY_RESOLVE_NOT_ENABLED（紅線、不進不可逆終態）",
               r.status_code == 403 and (r.json() or {}).get("code") == "SAFETY_RESOLVE_NOT_ENABLED",
               "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))
        r = client.get("/v1/safety-events/%s" % ce_tr, headers=AH)
        record("🔴 Critical：resolve 停用後事件仍停在 in_progress（v4、未被結案）",
               (r.json() or {}).get("status") == "in_progress" and (r.json() or {}).get("aggregate_version") == 4,
               "status=%s v=%s" % ((r.json() or {}).get("status"), (r.json() or {}).get("aggregate_version")))

        # 原 acknowledgement 冪等請求即使事件後來到 v4，仍須回當時保存的 v2 收據。
        r = client.post("/v1/safety-events/%s:acknowledge" % ce_tr, headers=ack_headers, json=reason)
        record("ALLOW 冪等重放回原 v2 response snapshot（不受後續影響）",
               r.status_code == 200 and r.json() == ack_snapshot, "status=%s v=%s" %
               (r.status_code, (r.json() or {}).get("aggregate_version")))

        r = client.get("/v1/safety-events/%s" % ce_tr, headers=AH)
        transitions = (r.json() or {}).get("transitions") or []
        record("ALLOW 詳情查回 3 筆 append-only 歷史與人工分類（resolve 停用、無第 4 筆）",
               r.status_code == 200 and len(transitions) == 3
               and [x.get("action_code") for x in transitions] == ["acknowledge", "start_response", "confirm"]
               and transitions[2].get("classification") == "human_confirmed",
               "status=%s actions=%s" % (r.status_code, [x.get("action_code") for x in transitions]))
        record("人工流程仍未觸發外部傳輸／升級通知",
               cnt("sos_transmissions") == "0" and cnt("safety_escalation_steps") == "0")

        ctx_sql = ("SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s'; "
                   "SET LOCAL app.user_id='%s'; SET LOCAL app.site_ids='%s';") % (INST, TA, PA, SITE_A1)
        _, _, err_append = run_as_api(cn, ctx_sql,
            "DO $$ BEGIN UPDATE safety_event_transitions SET note='竄改' WHERE event_id='%s'; "
            "RAISE EXCEPTION 'NO_ERROR'; EXCEPTION WHEN OTHERS THEN RAISE NOTICE 'GOT=%%',SQLSTATE; END $$;" % ce_tr)
        record("INTENTIONAL-BLOCK：app_api 竄改歷史 → 42501",
               "GOT=42501" in err_append, (err_append.strip().splitlines() or [""])[-1])

        _, _, err_owner = psql_script(cn,
            "DO $$ BEGIN UPDATE safety_event_transitions SET note='owner 竄改' WHERE event_id='%s'; "
            "RAISE EXCEPTION 'NO_ERROR'; EXCEPTION WHEN OTHERS THEN RAISE NOTICE 'GOT=%%',SQLSTATE; END $$;" % ce_tr)
        record("INTENTIONAL-BLOCK：具表權限路徑竄改歷史 → append-only trigger 0A000",
               "GOT=0A000" in err_owner, (err_owner.strip().splitlines() or [""])[-1])

        ce_bypass = str(uuid.uuid4())
        r = client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex},
                        json=sos_body(DEV_A, client_event_id=ce_bypass))
        _, _, err_bypass = run_as_api(cn, ctx_sql,
            "DO $$ BEGIN UPDATE safety_events SET status='resolved', aggregate_version=aggregate_version+1 "
            "WHERE id='%s'; RAISE EXCEPTION 'NO_ERROR'; "
            "EXCEPTION WHEN OTHERS THEN RAISE NOTICE 'GOT=%%',SQLSTATE; END $$;" % ce_bypass)
        record("BLOCKED：app_api 直接 open→resolved 繞過流程 → DB 45010 拒絕",
               r.status_code == 201 and "GOT=45010" in err_bypass,
               (err_bypass.strip().splitlines() or [""])[-1])

        # ── 租戶隔離（RLS）──
        r = client.get("/v1/safety-events", headers=BH)
        ids_b = {x.get("id") for x in (r.json().get("items") or [])}
        record("RLS：B 看不到 A 的事件（0）", r.status_code == 200 and ce1 not in ids_b and ce2 not in ids_b, "B見=%d" % len(ids_b))
        r = client.get("/v1/safety-events/%s" % ce1, headers=BH)
        record("RLS：B 取 A 的事件詳情 → 404（不洩漏存在）", r.status_code == 404, "status=%s" % r.status_code)

        # ── 401 / 403 ──
        r = client.get("/v1/safety-events")
        record("DENY 無 token → 401", r.status_code == 401, "status=%s" % r.status_code)
        r = client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex}, json=sos_body(DEV_B))
        record("DENY A 建 B 的 device → 403（device 不在情境）", r.status_code == 403, "status=%s" % r.status_code)
        r = client.get("/v1/safety-events", params={"site_id": SITE_B1}, headers=AH)
        record("DENY A 查 B 的 site → 403 SITE_SCOPE_DENIED", r.status_code == 403 and (r.json() or {}).get("code") == "SITE_SCOPE_DENIED", "status=%s" % r.status_code)

        # ── 驗證錯誤 ──
        r = client.post("/v1/sos-events", headers=AH, json=sos_body(DEV_A))  # 缺 Idempotency-Key
        record("DENY 缺 Idempotency-Key → 400", r.status_code == 400, "status=%s" % r.status_code)
        bad = sos_body(DEV_A); bad["payload_hash"] = "nothex"
        r = client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex}, json=bad)
        record("DENY 非法 payload_hash → 400", r.status_code == 400, "status=%s" % r.status_code)
        bad2 = sos_body(DEV_A); del bad2["device_id"]
        r = client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex}, json=bad2)
        record("DENY 缺 device_id → 400", r.status_code == 400, "status=%s" % r.status_code)

        # ── site_id 過濾（正例）──
        r = client.get("/v1/safety-events", params={"site_id": SITE_A1}, headers=AH)
        record("ALLOW 以自家 site_id 過濾 → 200、含本租戶事件", r.status_code == 200 and len(r.json().get("items") or []) >= 2, "n=%d" % len(r.json().get("items") or []))

        # ── Major#1 負向：site-scoped 情境看不到他 site 事件（RLS 只隔 tenant、site-scope 須另擋）──
        # 以 tenant-wide A 在 SITE_A2 的 device 建一筆事件；site-scoped 的 A2（scope=SITE_A1）不得看到／取到。
        ce_a2 = str(uuid.uuid4())
        r = client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex},
                        json=sos_body(DEV_A2, client_event_id=ce_a2))
        record("前置：A（tenant-wide）在 SITE_A2 device 建事件 → 201", r.status_code == 201, "status=%s" % r.status_code)
        A2H = {"Authorization": "Bearer " + tok(issuer, PA2, CTX_A2, TA)}
        r = client.get("/v1/safety-events", headers=A2H)
        ids_a2scope = {x.get("id") for x in (r.json().get("items") or [])}
        record("Major#1：site-scoped(A@SITE_A1) 列表看不到 SITE_A2 事件（同租戶跨 site 隔離）",
               r.status_code == 200 and ce_a2 not in ids_a2scope and ce1 in ids_a2scope,
               "見A2=%s 見ce1=%s" % (ce_a2 in ids_a2scope, ce1 in ids_a2scope))
        r = client.get("/v1/safety-events/%s" % ce_a2, headers=A2H)
        record("Major#1：site-scoped 取他 site 事件詳情 → 404（不洩漏）", r.status_code == 404, "status=%s" % r.status_code)

        # ── Major#2 負向：無情境 app_api INSERT → 42501（ProgrammingError）→ ContextScopeDenied（映 403）──
        scope_mapped = False
        conn = app.state.engine.connect()
        try:
            tx = conn.begin()
            conn.execute(text("SET LOCAL ROLE app_api"))  # 不注入 app.tenant_id/installation_id → RLS WITH CHECK 42501
            ev = build_event("sos", "app_button", DEV_A, dedupe_key=str(uuid.uuid4()),
                             detected_at="2026-10-24T09:00:00+00:00", rule_version="sos-manual-v1",
                             event_id=str(uuid.uuid4()))
            try:
                SqlSafetyStore(conn).insert_open_event(ev)
            except ContextScopeDenied:
                scope_mapped = True
            except Exception:  # noqa: BLE001
                scope_mapped = False
            tx.rollback()
        finally:
            conn.close()
        record("Major#2：無情境 INSERT 42501（ProgrammingError）→ ContextScopeDenied（映 403、非 500）", scope_mapped)

        # ── Major#3：列舉驗證＋cursor 分頁 ──
        r = client.get("/v1/safety-events", params={"event_type": "garbage"}, headers=AH)
        record("Major#3：event_type 非列舉 → 400（不靜默回 200）", r.status_code == 400, "status=%s" % r.status_code)
        r = client.get("/v1/safety-events", params={"status": "garbage"}, headers=AH)
        record("Major#3：status 非列舉 → 400", r.status_code == 400, "status=%s" % r.status_code)
        r = client.get("/v1/safety-events", params={"cursor": "!!!notbase64"}, headers=AH)
        record("Major#3：非法 cursor → 400", r.status_code == 400, "status=%s" % r.status_code)
        # 建到超過一頁（PAGE_SIZE=50）：目前 A@SITE_A1 已有數筆，補到 >55，驗 keyset 分頁遍歷無漏無重。
        from modules.safety.api import PAGE_SIZE as _PS
        need = _PS + 5
        for _ in range(need):
            client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex},
                        json=sos_body(DEV_A, client_event_id=str(uuid.uuid4())))
        seen, cursor, pages, dup = [], None, 0, False
        while True:
            params = {"cursor": cursor} if cursor else {}
            r = client.get("/v1/safety-events", params=params, headers=AH)
            if r.status_code != 200:
                break
            j = r.json(); page_ids = [x.get("id") for x in (j.get("items") or [])]
            if any(i in seen for i in page_ids):
                dup = True
            seen += page_ids
            pages += 1
            cursor = j.get("next_cursor")
            if not cursor or pages > 20:
                break
        record("Major#3：第一頁恰 PAGE_SIZE 筆且有 next_cursor（分頁成立）", pages >= 2, "pages=%d" % pages)
        record("Major#3：cursor 遍歷無重複、第 51+ 筆可達（總數≥need）", (not dup) and len(set(seen)) >= need, "unique=%d need=%d dup=%s" % (len(set(seen)), need, dup))

        # ── Codex R2 Major#1：建立事件時 asset 須同受 site-scope（跨站 asset 關聯應 403）──
        # A2（site-scoped SITE_A1）用 SITE_A1 device ＋ 同租戶 SITE_A2 asset → 403（asset 不在 site 情境）。
        r = client.post("/v1/sos-events", headers={**A2H, "Idempotency-Key": "idem-" + uuid.uuid4().hex},
                        json={**sos_body(DEV_A), "asset_id": ASSET_A2})
        record("Major#1：site-scoped 以跨站 asset(SITE_A2) 建事件 → 403（asset site-scope 承重）", r.status_code == 403, "status=%s" % r.status_code)
        r = client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex},
                        json={**sos_body(DEV_A), "asset_id": ASSET_A1})
        record("對照：已授權人員以同站 asset(SITE_A1) 建事件 → 201（正例）", r.status_code == 201, "status=%s" % r.status_code)

        # ── Codex R2 Minor#1：可 base64 解但內容壞的 cursor → 400（非 500）──
        bad_cursor = base64.urlsafe_b64encode(b"notatime|notauuid").decode("ascii")
        r = client.get("/v1/safety-events", params={"cursor": bad_cursor}, headers=AH)
        record("Minor#1：語意非法 cursor（可解碼內容壞）→ 400（非 500）", r.status_code == 400, "status=%s" % r.status_code)

        # ── Codex R2 Minor#2：simulated 不得靜默丟棄——落 evidence_summary、詳情可辨──
        ce_sim = str(uuid.uuid4())
        sim_body = sos_body(DEV_A, client_event_id=ce_sim); sim_body["simulated"] = True
        r = client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex}, json=sim_body)
        r2 = client.get("/v1/safety-events/%s" % ce_sim, headers=AH)
        sim_ok = (r.status_code == 201 and r2.status_code == 200
                  and isinstance(r2.json().get("evidence_summary"), dict)
                  and r2.json()["evidence_summary"].get("simulated") is True)
        record("Minor#2：simulated=true 落 evidence_summary、詳情可辨（非靜默丟棄）", sim_ok,
               "esum=%s" % (r2.json() or {}).get("evidence_summary"))
        r = client.get("/v1/safety-events/%s" % ce1, headers=AH)
        record("Minor#2：預設 simulated=false 亦落 evidence_summary", (r.json() or {}).get("evidence_summary", {}).get("simulated") is False,
               "esum=%s" % (r.json() or {}).get("evidence_summary"))

        # ── Codex R3 Minor：asset site-scope 為 application 邊界不變量（內部直呼 create_sos_event 亦擋跨站 asset）──
        asset_invariant = False
        conn2 = app.state.engine.connect()
        try:
            tx2 = conn2.begin()
            conn2.execute(text("SET LOCAL ROLE app_api"))
            conn2.execute(text("SET LOCAL app.installation_id = '%s'" % INST))
            conn2.execute(text("SET LOCAL app.tenant_id = '%s'" % TA))
            conn2.execute(text("SET LOCAL app.site_ids = '%s'" % SITE_A1))
            try:
                create_sos_event(SqlSafetyStore(conn2), {
                    "client_event_id": str(uuid.uuid4()), "device_id": DEV_A, "trigger_source": "app_button",
                    "triggered_at": "2026-10-24T09:00:00+00:00", "payload_hash": "a" * 64, "asset_id": ASSET_A2},
                    principal_id=PA2)
            except SiteScopeDenied:
                asset_invariant = True
            except Exception:  # noqa: BLE001
                asset_invariant = False
            tx2.rollback()
        finally:
            conn2.close()
        record("R3 Minor：create_sos_event 內部直呼跨站 asset → SiteScopeDenied（邊界不變量、非僅 route）", asset_invariant)

        # ── Codex R4 Major：device site-scope 亦為 application 邊界不變量（內部直呼跨站 device → SiteScopeDenied、非僅 route）──
        device_invariant = False
        conn3 = app.state.engine.connect()
        try:
            tx3 = conn3.begin()
            conn3.execute(text("SET LOCAL ROLE app_api"))
            conn3.execute(text("SET LOCAL app.installation_id = '%s'" % INST))
            conn3.execute(text("SET LOCAL app.tenant_id = '%s'" % TA))
            conn3.execute(text("SET LOCAL app.site_ids = '%s'" % SITE_A1))
            try:
                create_sos_event(SqlSafetyStore(conn3), {
                    "client_event_id": str(uuid.uuid4()), "device_id": DEV_A2, "trigger_source": "app_button",
                    "triggered_at": "2026-10-24T09:00:00+00:00", "payload_hash": "a" * 64},
                    principal_id=PA2)  # DEV_A2 在 SITE_A2、情境外
            except SiteScopeDenied:
                device_invariant = True
            except Exception:  # noqa: BLE001
                device_invariant = False
            tx3.rollback()
        finally:
            conn3.close()
        record("R4 Major：create_sos_event 內部直呼跨站 device → SiteScopeDenied（邊界不變量、非僅 route）", device_invariant)

        # ── Codex R3 Minor：position_snapshot 非法型別 → 400（不靜默吞）──
        bad_ps = sos_body(DEV_A); bad_ps["position_snapshot"] = "not-an-object"
        r = client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex}, json=bad_ps)
        record("R3 Minor：position_snapshot 非法型別 → 400（不靜默吞）", r.status_code == 400, "status=%s" % r.status_code)

        # ── Codex R5 Minor：直接覆蓋 payload_hash fullmatch（拒 64hex+換行/65 字元）與 receipt 缺值 fail-closed ──
        nl = sos_body(DEV_A); nl["payload_hash"] = "a" * 64 + "\n"
        r = client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex}, json=nl)
        record("R5 Minor：payload_hash 64hex+尾換行 → 400（fullmatch 拒）", r.status_code == 400, "status=%s" % r.status_code)
        c65 = sos_body(DEV_A); c65["payload_hash"] = "a" * 65
        r = client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex}, json=c65)
        record("R5 Minor：payload_hash 65 字元 → 400（fullmatch 拒）", r.status_code == 400, "status=%s" % r.status_code)
        failclosed = False
        try:
            _replay_or_conflict({"id": str(uuid.uuid4()), "server_received_at": "2026-10-24T09:00:00+00:00",
                                 "aggregate_version": 1, "evidence_summary": {"payload_hash": "a" * 64}}, "a" * 64)
        except DuplicateOpenEvent:
            failclosed = True
        except Exception:  # noqa: BLE001
            failclosed = False
        record("R5 Minor：既有事件缺 server_receipt_id → fail-closed（DuplicateOpenEvent、不隨機生 UUID）", failclosed)

        # ── SECURITY RED：跨租戶 ID 探測＋同站未授權人員 ──
        # 同一 client_event_id 在不同租戶應各自成立；不能用 409/201 差異猜到別家是否已有該 ID。
        shared_client_id = str(uuid.uuid4())
        rb = client.post("/v1/sos-events", headers={**BH, "Idempotency-Key": "idem-" + uuid.uuid4().hex},
                         json=sos_body(DEV_B, client_event_id=shared_client_id))
        ra = client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex},
                         json=sos_body(DEV_A, client_event_id=shared_client_id))
        record("SECURITY：A/B 可各自使用相同 client_event_id 建立，不能探測別租戶事件存在性",
               rb.status_code == 201 and ra.status_code == 201,
               "B=%s A=%s" % (rb.status_code, ra.status_code))

        # 相同 event UUID 進到下游 evidence/escalation 也必須 tenant-safe，不能把 oracle 延後到子表。
        child_evidence_id = str(uuid.uuid4())
        child_sql = f"""
INSERT INTO safety_event_evidence (installation_id,tenant_id,event_id,evidence_type,evidence_id,role,summary_hash)
VALUES ('{INST}','{TA}','{shared_client_id}','user_input','{child_evidence_id}','supporting','{'c' * 64}'),
       ('{INST}','{TB}','{shared_client_id}','user_input','{child_evidence_id}','supporting','{'c' * 64}');
INSERT INTO safety_escalation_steps (installation_id,tenant_id,safety_event_id,step_no,target_type,target_ref,channel)
VALUES ('{INST}','{TA}','{shared_client_id}',1,'test','same-target','test-channel'),
       ('{INST}','{TB}','{shared_client_id}',1,'test','same-target','test-channel');
"""
        rc_child, _, err_child = psql_script(cn, child_sql)
        record("SECURITY：A/B 相同 event UUID 的 evidence/escalation 唯一鍵仍各自獨立",
               rc_child == 0, "rc=%s %s" % (rc_child, err_child[-120:]))

        # PA2 與 DEV_A 雖同 tenant/site，但沒有明確的人員－裝置 SOS 授權，必須拒絕且零寫入。
        unauthorized_id = str(uuid.uuid4())
        before_unauthorized = cnt("safety_events WHERE id='%s'" % unauthorized_id)
        ru = client.post("/v1/sos-events", headers={**A2H, "Idempotency-Key": "idem-" + uuid.uuid4().hex},
                         json=sos_body(DEV_A, client_event_id=unauthorized_id))
        after_unauthorized = cnt("safety_events WHERE id='%s'" % unauthorized_id)
        record("SECURITY：同站但未獲人員－裝置授權者發起 SOS → 403、零寫入",
               ru.status_code == 403 and before_unauthorized == after_unauthorized == "0",
               "status=%s before=%s after=%s" % (ru.status_code, before_unauthorized, after_unauthorized))

        # 有人裝 grant 但沒有角色能力，仍要 fail-closed。
        no_role_id = str(uuid.uuid4())
        rr = client.post("/v1/sos-events", headers={**A3H, "Idempotency-Key": "idem-" + uuid.uuid4().hex},
                         json=sos_body(DEV_A, client_event_id=no_role_id))
        record("SECURITY：有人裝 grant 但無 safety.sos.trigger_self 能力 → 403、零寫入",
               rr.status_code == 403 and cnt("safety_events WHERE id='%s'" % no_role_id) == "0",
               "status=%s" % rr.status_code)

        # hardware_button 必須是裝置已驗證能力；先拒絕，再補 verified capability 後允許。
        hw_denied = client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex},
                                json=sos_body(DEV_A, trigger="hardware_button"))
        rc_hw, _, err_hw = psql_script(cn, f"""
INSERT INTO device_capabilities (installation_id, tenant_id, device_id, capability_code, status, source, verified_at, verified_by)
VALUES ('{INST}','{TA}','{DEV_A}','input.sos_button','verified','provisioning',now(),'{PA}');
""")
        hw_allowed = client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex},
                                 json=sos_body(DEV_A, trigger="hardware_button")) if rc_hw == 0 else None
        record("SECURITY：hardware_button 缺 verified input.sos_button → 403；補能力後 → 201",
               hw_denied.status_code == 403 and rc_hw == 0 and hw_allowed is not None and hw_allowed.status_code == 201,
               "deny=%s seed=%s allow=%s %s" % (hw_denied.status_code, rc_hw,
                                                  getattr(hw_allowed, "status_code", None), err_hw[-80:]))

        # auto_fall 必須具備 verified motion.accelerometer；DEV_A2 尚未配置，先拒絕，配置後允許。
        af_denied = client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex},
                                json=sos_body(DEV_A2, trigger="auto_fall"))
        rc_af, _, err_af = psql_script(cn, f"""
INSERT INTO device_capabilities (installation_id, tenant_id, device_id, capability_code, status, source, verified_at, verified_by)
VALUES ('{INST}','{TA}','{DEV_A2}','motion.accelerometer','verified','provisioning',now(),'{PA}');
""")
        af_allowed = client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex},
                                 json=sos_body(DEV_A2, trigger="auto_fall")) if rc_af == 0 else None
        record("SECURITY：auto_fall 缺 verified motion.accelerometer → 403；補能力後 → 201",
               af_denied.status_code == 403 and rc_af == 0 and af_allowed is not None and af_allowed.status_code == 201,
               "deny=%s seed=%s allow=%s %s" % (af_denied.status_code, rc_af,
                                                  getattr(af_allowed, "status_code", None), err_af[-80:]))

        # 撤銷／過期必須立即生效，不能因舊 token 或舊 grant 繼續放行。
        def post_app():
            return client.post("/v1/sos-events", headers={**AH, "Idempotency-Key": "idem-" + uuid.uuid4().hex},
                               json=sos_body(DEV_A))

        psql_script(cn, f"UPDATE sos_principal_device_grants SET status='revoked' WHERE tenant_id='{TA}' AND principal_id='{PA}' AND device_id='{DEV_A}';")
        revoked_grant = post_app()
        psql_script(cn, f"UPDATE sos_principal_device_grants SET status='active' WHERE tenant_id='{TA}' AND principal_id='{PA}' AND device_id='{DEV_A}';")
        record("SECURITY：人裝授權撤銷後立即 403", revoked_grant.status_code == 403, "status=%s" % revoked_grant.status_code)

        psql_script(cn, f"UPDATE sos_principal_device_grants SET valid_from=now()-interval '2 hours', valid_until=now()-interval '1 hour' WHERE tenant_id='{TA}' AND principal_id='{PA}' AND device_id='{DEV_A}';")
        expired_grant = post_app()
        psql_script(cn, f"UPDATE sos_principal_device_grants SET valid_from=now(), valid_until=NULL WHERE tenant_id='{TA}' AND principal_id='{PA}' AND device_id='{DEV_A}';")
        record("SECURITY：人裝授權過期後 403", expired_grant.status_code == 403, "status=%s" % expired_grant.status_code)

        psql_script(cn, f"UPDATE role_assignments SET status='revoked' WHERE tenant_id='{TA}' AND principal_id='{PA}' AND role_id='{ROLE_A}';")
        revoked_role = post_app()
        psql_script(cn, f"UPDATE role_assignments SET status='active' WHERE tenant_id='{TA}' AND principal_id='{PA}' AND role_id='{ROLE_A}';")
        record("SECURITY：角色撤銷後立即 403", revoked_role.status_code == 403, "status=%s" % revoked_role.status_code)

        psql_script(cn, f"UPDATE role_assignments SET valid_from=now()-interval '2 hours', valid_until=now()-interval '1 hour' WHERE tenant_id='{TA}' AND principal_id='{PA}' AND role_id='{ROLE_A}';")
        expired_role = post_app()
        psql_script(cn, f"UPDATE role_assignments SET valid_from=now(), valid_until=NULL WHERE tenant_id='{TA}' AND principal_id='{PA}' AND role_id='{ROLE_A}';")
        record("SECURITY：角色指派過期後 403", expired_role.status_code == 403, "status=%s" % expired_role.status_code)

        # application 內部 caller 不得在 PA2 的 DB 情境冒用已授權 PA。
        actor_mismatch_denied = False
        transition_actor_mismatch_denied = False
        conn4 = app.state.engine.connect()
        try:
            tx4 = conn4.begin()
            conn4.execute(text("SET LOCAL ROLE app_api"))
            conn4.execute(text("SET LOCAL app.installation_id = '%s'" % INST))
            conn4.execute(text("SET LOCAL app.tenant_id = '%s'" % TA))
            conn4.execute(text("SET LOCAL app.user_id = '%s'" % PA2))
            conn4.execute(text("SET LOCAL app.site_ids = '%s'" % SITE_A1))
            try:
                create_sos_event(SqlSafetyStore(conn4), sos_body(DEV_A), principal_id=PA)
            except PermissionDenied:
                actor_mismatch_denied = True
            try:
                SqlSafetyStore(conn4).apply_event_action(
                    event_id=ce1, action="acknowledge", expected_version=1,
                    actor_id=PA, reason_code="impersonation", note="不可冒用別人處理事件",
                    classification=None, idempotency_key="internal-actor-mismatch",
                    request_hash="c" * 64,
                )
            except PermissionDenied:
                transition_actor_mismatch_denied = True
            tx4.rollback()
        finally:
            conn4.close()
        record("SECURITY：PA2 情境冒用 PA principal_id 的內部呼叫 → PermissionDenied", actor_mismatch_denied)
        record("SECURITY：事件處理 adapter 直呼也不可冒用另一位 actor → PermissionDenied",
               transition_actor_mismatch_denied)

        # 故意違規：site-scoped APP role 不得替另一站裝置建立人裝 grant。
        cross_site_ctx = ("SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s'; "
                          "SET LOCAL app.user_id='%s'; SET LOCAL app.site_ids='%s';") % (INST, TA, PA2, SITE_A1)
        rc_cross, _, err_cross = run_as_api(cn, cross_site_ctx,
            "INSERT INTO sos_principal_device_grants (installation_id,tenant_id,principal_id,device_id,created_by,reason) "
            "VALUES ('%s','%s','%s','%s','%s','blocked cross-site');" % (INST, TA, PA2, DEV_A2, PA2))
        record("BLOCKED：SITE_A1 情境建立 SITE_A2 裝置 SOS grant → DB 拒絕",
               rc_cross != 0 and ("42501" in err_cross or "row-level security" in err_cross.lower()),
               "rc=%s err=%s" % (rc_cross, err_cross[-140:]))

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "") for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====" % (sum(1 for x in results if x[1]), len(results))
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-SAFETY-HARDENING" / "commands" / "verify-safety-http-summary.txt"
        if not no_summary_write:
            try:
                publish_evidence_text(
                    out_f,
                    summary + "\n產生時間(本機)：" + time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                    evidence_root=PLATFORM_ROOT / "qf" / "evidence",
                )
            except EvidencePublishError as ex:
                print("WARN summary: %s" % ex, file=sys.stderr)
                ok = False
        else:
            print("EVIDENCE_WRITE=SKIPPED (--no-summary-write)", flush=True)
        print("\n" + summary, flush=True)
        return 0 if ok else 1
    finally:
        sh(["docker", "rm", "-f", cn])


if __name__ == "__main__":
    sys.exit(main())
