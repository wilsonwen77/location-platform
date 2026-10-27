#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T04 R2 認證 HTTP 整合測試（FastAPI /v1/me）。

用 starlette TestClient 實跑 app（fastapi/httpx 本機 3.12.10 可用），後端接固定 digest postgis 容器
（-p 映射到 host port），走真實鏈：HTTP Bearer → auth 依賴 → 驗證器 → per-request SET LOCAL → RLS → CurrentUser。
退出碼：全 PASS=0；任一 FAIL 或基礎設施問題=非零。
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
sys.path.insert(0, str(PLATFORM_ROOT / "apps" / "api-host" / "src"))

from scripts.evidence_output import EvidencePublishError, publish_evidence_text  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from api_host.main import create_app  # noqa: E402
from api_host.security import AuthConfig, NoRevocation, StaticAuthz, SingleKeySecrets, SystemClock  # noqa: E402
from modules.identity import jws  # noqa: E402
from modules.identity.issuer import IssuerConfig, LocalTestIssuer  # noqa: E402

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"
HOST_PORT = 55432

ISS = "https://local-test-issuer.location.test"
AUD = "location-api"
SECRET = b"t04-r1-local-test-issuer-hs256-secret-DO-NOT-USE-IN-PROD"
KID = "t04-test-key-1"
AUTHZ = 7

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
PA = "a0000000-0000-0000-0000-0000000000a1"
PB = "b0000000-0000-0000-0000-0000000000b1"
PA2 = "a0000000-0000-0000-0000-0000000000a2"  # 同租戶 A 的第二個 principal（F3）
CTX_A = "c0000000-0000-0000-0000-00000000000a"
CTX_B = "c0000000-0000-0000-0000-00000000000b"
CTX_A2 = "c0000000-0000-0000-0000-0000000000a2"  # 屬 PA2 的 context（F3）
SITE_A = "50000000-0000-0000-0000-0000000000a1"  # 租戶 A 的站點（F5 site_ids）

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


def wait_ready(cn, tries=60):
    for _ in range(tries):
        rc, out, _ = sh(["docker", "exec", cn, "psql",
                         "postgresql://%s:%s@127.0.0.1:5432/%s" % (PGUSER, PGPW, PGDB),
                         "-tAc", "SELECT 1"])
        if rc == 0 and out.strip() == "1":
            return True
        time.sleep(1)
    return False


def mint_full(sub, tenant, ctx, now, exp_delta=600, kid=KID, sid=None):
    claims = {
        "iss": ISS, "aud": AUD, "sub": sub, "jti": "jti-" + sub[:8],
        "sid": sid or ("s-" + sub[:8]),
        "iat": now - 60, "nbf": now - 60, "exp": now + exp_delta,
        "installation_id": INST, "brand_id": "brand-1", "tenant_id": tenant,
        "active_context_id": ctx, "organization_id": "org-1", "membership_id": "mem-" + sub[:8],
        "authz_version": AUTHZ, "acr": "urn:loc:aal1", "amr": ["pwd"],
    }
    return jws.sign({"kid": kid}, claims, SECRET)


def main():
    cn = "loc-t04-http-%d" % int(time.time())
    rc, _, err = sh(["docker", "run", "-d", "--name", cn,
                     "-p", "%d:5432" % HOST_PORT,
                     "-e", "POSTGRES_USER=%s" % PGUSER, "-e", "POSTGRES_PASSWORD=%s" % PGPW,
                     "-e", "POSTGRES_DB=%s" % PGDB, IMAGE])
    if rc != 0:
        print("INFRA-FAIL 無法啟動容器: " + err.strip(), file=sys.stderr)
        return 2
    try:
        if not wait_ready(cn):
            print("INFRA-FAIL 容器未就緒", file=sys.stderr)
            return 2
        for f in sorted(MIG_DIR.glob("0*.sql")):
            rc, _, e = psql_script(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                print("INFRA-FAIL migration %s: %s" % (f.name, e[-200:]), file=sys.stderr)
                return 2
        psql_script(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES
 ('{TA}','{INST}','tenantA','A'),('{TB}','{INST}','tenantB','B');
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name) VALUES
 ('{PA}','{INST}','{TA}','sub-A','Alice'),('{PB}','{INST}','{TB}','sub-B','Bob'),
 ('{PA2}','{INST}','{TA}','sub-A2','Avery');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A}','{INST}','{TA}','siteA','Site A');
INSERT INTO active_contexts (id, installation_id, tenant_id, principal_id, site_id) VALUES
 ('{CTX_A}','{INST}','{TA}','{PA}','{SITE_A}'),('{CTX_B}','{INST}','{TB}','{PB}',NULL),
 ('{CTX_A2}','{INST}','{TA}','{PA2}',NULL);
""")

        dsn = "postgresql+psycopg2://%s:%s@127.0.0.1:%d/%s" % (PGUSER, PGPW, HOST_PORT, PGDB)
        app = create_app(
            dsn=dsn, auth=AuthConfig(iss=ISS, aud=AUD, secret=SECRET, kid=KID),
            clock=SystemClock(), secrets=SingleKeySecrets(SECRET, KID),
            revocation=NoRevocation(), authz=StaticAuthz(AUTHZ),
        )
        # host port 連線重試（Windows Docker 埠映射可能略慢）
        ready = False
        for _ in range(30):
            try:
                with app.state.engine.connect() as c:
                    c.execute(text("SELECT 1"))
                ready = True
                break
            except Exception:
                time.sleep(1)
        record("host 連線就緒（psycopg2→映射埠）", ready)
        if not ready:
            return 2

        issuer = LocalTestIssuer(IssuerConfig(iss=ISS, aud=AUD, secret=SECRET, kid=KID),
                                 now_epoch=SystemClock().now_epoch)
        client = TestClient(app)

        # health
        r = client.get("/health/live")
        record("GET /health/live → 200 ok", r.status_code == 200 and r.json().get("status") == "ok",
               "status=%s" % r.status_code)

        # ALLOW A：test issuer 簽發 → /v1/me 回 A 的 CurrentUser
        tok_a = issuer.mint_access_token(sub=PA, sid="sidA", jti="jtiA", installation_id=INST,
                                         brand_id="brand-1", tenant_id=TA, active_context_id=CTX_A,
                                         organization_id="org-1", membership_id="memA", authz_version=AUTHZ)
        r = client.get("/v1/me", headers={"Authorization": "Bearer " + tok_a})
        body = r.json() if r.status_code == 200 else {}
        record("ALLOW A /v1/me → 200 且回 A 身分（含 F5 site_ids 由 DB 權威 context 衍生）",
               r.status_code == 200 and body.get("id") == PA and body.get("tenant_id") == TA
               and body.get("display_name") == "Alice" and body.get("roles") == []
               and body.get("site_ids") == [SITE_A],
               "status=%s site_ids=%s" % (r.status_code, body.get("site_ids")))

        # ALLOW B
        tok_b = issuer.mint_access_token(sub=PB, sid="sidB", jti="jtiB", installation_id=INST,
                                         brand_id="brand-1", tenant_id=TB, active_context_id=CTX_B,
                                         organization_id="org-1", membership_id="memB", authz_version=AUTHZ)
        r = client.get("/v1/me", headers={"Authorization": "Bearer " + tok_b})
        body = r.json() if r.status_code == 200 else {}
        record("ALLOW B /v1/me → 200 且回 B 身分",
               r.status_code == 200 and body.get("tenant_id") == TB and body.get("display_name") == "Bob",
               "status=%s tenant=%s" % (r.status_code, body.get("tenant_id")))

        # DENY 無 Authorization → 401 AUTH_TOKEN_MISSING
        r = client.get("/v1/me")
        record("DENY 無 token → 401 AUTH_TOKEN_MISSING",
               r.status_code == 401 and r.json().get("code") == "AUTH_TOKEN_MISSING",
               "status=%s code=%s" % (r.status_code, r.json().get("code")))

        # DENY 壞 token → 401 AUTH_TOKEN_INVALID
        r = client.get("/v1/me", headers={"Authorization": "Bearer not-a-jwt"})
        record("DENY 壞 token → 401 AUTH_TOKEN_INVALID",
               r.status_code == 401 and r.json().get("code") == "AUTH_TOKEN_INVALID",
               "status=%s code=%s" % (r.status_code, r.json().get("code")))

        # DENY 跨租戶：token 宣稱 tenant=A 但 sub=PB（B 的 principal）→ RLS 下查不到 → 401（不洩漏存在）
        now = SystemClock().now_epoch()
        tok_cross = mint_full(PB, TA, CTX_A, now)
        r = client.get("/v1/me", headers={"Authorization": "Bearer " + tok_cross})
        record("DENY 跨租戶 token（A 情境指向 B principal）→ 401",
               r.status_code == 401 and r.json().get("code") == "AUTH_TOKEN_INVALID",
               "status=%s code=%s" % (r.status_code, r.json().get("code")))

        # DENY 過期 token → 401
        tok_exp = mint_full(PA, TA, CTX_A, now, exp_delta=-10)
        r = client.get("/v1/me", headers={"Authorization": "Bearer " + tok_exp})
        record("DENY 過期 token → 401",
               r.status_code == 401 and r.json().get("code") == "AUTH_TOKEN_INVALID",
               "status=%s code=%s" % (r.status_code, r.json().get("code")))

        # A DENY 畸形 JWS（header base64 合法但非 JSON）→ 401（不得 HTTP 500）
        import base64 as _b64
        _h = _b64.urlsafe_b64encode(b"not-json").rstrip(b"=").decode()
        tok_malformed = "%s.%s.%s" % (_h, _h, _h)
        r = client.get("/v1/me", headers={"Authorization": "Bearer " + tok_malformed})
        record("A DENY 畸形 JWS → 401（非 500）",
               r.status_code == 401 and r.json().get("code") == "AUTH_TOKEN_INVALID",
               "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))

        # F3 DENY 同租戶跨 principal context：sub=PA 但 active_context_id=CTX_A2（屬 PA2）
        # → context 不隸屬此 principal → 401（不混配出「A 身分＋A2 站點」）。
        tok_ctxmix = mint_full(PA, TA, CTX_A2, now)
        r = client.get("/v1/me", headers={"Authorization": "Bearer " + tok_ctxmix})
        record("F3 DENY 同租戶拿他人 context（PA＋CTX_A2）→ 401",
               r.status_code == 401 and r.json().get("code") == "AUTH_TOKEN_INVALID",
               "status=%s code=%s" % (r.status_code, r.json().get("code")))

        # F7 DENY 錯 kid：相同 secret 但 header kid 不符 → secret_for 直接拋 JwsError → 401。
        tok_wrongkid = mint_full(PA, TA, CTX_A, now, kid="wrong-kid")
        r = client.get("/v1/me", headers={"Authorization": "Bearer " + tok_wrongkid})
        record("F7 DENY 錯 kid token → 401",
               r.status_code == 401 and r.json().get("code") == "AUTH_TOKEN_INVALID",
               "status=%s code=%s" % (r.status_code, r.json().get("code")))

        # F7 常駐覆蓋（Codex R4b 建議）：缺 kid／kid=None／kid 空字串 皆須 401（kid 不符一律拒）。
        claims_kid = dict(
            iss=ISS, aud=AUD, sub=PA, jti="k", sid="k", iat=now - 60, nbf=now - 60, exp=now + 600,
            installation_id=INST, brand_id="brand-1", tenant_id=TA, active_context_id=CTX_A,
            organization_id="org-1", membership_id="memk", authz_version=AUTHZ, acr="urn:loc:aal1", amr=["pwd"],
        )
        for _label, _hdr in (("缺 kid", {}), ("kid=None", {"kid": None}), ("kid 空字串", {"kid": ""})):
            _tok = jws.sign(_hdr, claims_kid, SECRET)
            r = client.get("/v1/me", headers={"Authorization": "Bearer " + _tok})
            record("F7 DENY %s → 401" % _label,
                   r.status_code == 401 and r.json().get("code") == "AUTH_TOKEN_INVALID",
                   "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))

        # F7(R4) DENY 空金鑰＋未知 kid：以空金鑰自簽、header 放未知 kid。
        # 舊版（已移除）secret_for 回 b"" 會讓空金鑰簽章吻合而被接受（P1）；現版未知 kid 直接拒 → 401。
        claims_evil = {
            "iss": ISS, "aud": AUD, "sub": PA, "jti": "evil", "sid": "evil",
            "iat": now - 60, "nbf": now - 60, "exp": now + 600,
            "installation_id": INST, "brand_id": "brand-1", "tenant_id": TA,
            "active_context_id": CTX_A, "organization_id": "org-1", "membership_id": "mem-evil",
            "authz_version": AUTHZ, "acr": "urn:loc:aal1", "amr": ["pwd"],
        }
        tok_emptykey = jws.sign({"kid": "attacker-unknown-kid"}, claims_evil, b"")
        r = client.get("/v1/me", headers={"Authorization": "Bearer " + tok_emptykey})
        record("F7(R4) DENY 空金鑰＋未知 kid 自簽繞過 → 401（P1 修補）",
               r.status_code == 401 and r.json().get("code") == "AUTH_TOKEN_INVALID",
               "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))

        # F2 DENY 已撤銷 sid（HTTP 層）：另建帶「會撤銷」adapter 的 app；合法簽章但 sid 在撤銷名單 → 401。
        class _RevokeSet:
            def __init__(self, sids):
                self._sids = set(sids)
            def is_revoked(self, sid, jti):
                return sid in self._sids
        app_rev = create_app(
            dsn=dsn, auth=AuthConfig(iss=ISS, aud=AUD, secret=SECRET, kid=KID),
            clock=SystemClock(), secrets=SingleKeySecrets(SECRET, KID),
            revocation=_RevokeSet({"revoked-sid-1"}), authz=StaticAuthz(AUTHZ),
        )
        client_rev = TestClient(app_rev)
        tok_revoked = mint_full(PA, TA, CTX_A, now, sid="revoked-sid-1")
        r = client_rev.get("/v1/me", headers={"Authorization": "Bearer " + tok_revoked})
        record("F2 DENY 已撤銷 sid（撤銷 adapter 生效）→ 401",
               r.status_code == 401 and r.json().get("code") == "AUTH_TOKEN_INVALID",
               "status=%s code=%s" % (r.status_code, r.json().get("code")))

        # F2 對照：同一 token 在「不檢查撤銷」app 仍可過（證明是撤銷關卡擋下、非其他原因）。
        r_ok = client.get("/v1/me", headers={"Authorization": "Bearer " + tok_revoked})
        record("F2 對照：同 token 在 NoRevocation app → 200（證撤銷關卡承重）",
               r_ok.status_code == 200 and r_ok.json().get("id") == PA,
               "status=%s" % r_ok.status_code)

        # F1 未設定的入口殼（create_app() 無任何依賴）：受保護路由 fail-closed，不得 500、不得放行。
        shell = create_app()  # 無 dsn/auth/secrets/revocation/authz
        client_shell = TestClient(shell, raise_server_exceptions=False)
        r = client_shell.get("/v1/me", headers={"Authorization": "Bearer " + tok_a})
        record("F1 入口殼 /v1/me → 401 fail-closed（非 500、非放行）",
               r.status_code == 401 and r.json().get("code") == "AUTH_TOKEN_INVALID",
               "status=%s code=%s" % (r.status_code, (r.json() or {}).get("code")))
        r = client_shell.get("/health/ready")
        record("F1 入口殼 /health/ready → 503 degraded（不假裝就緒）",
               r.status_code == 503 and r.json().get("status") == "degraded",
               "status=%s body.status=%s" % (r.status_code, r.json().get("status")))

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for x in results if x[1]), len(results))
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-T04" / "commands" / "verify-auth-http-summary.txt"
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
        sh(["docker", "rm", "-f", cn])


if __name__ == "__main__":
    sys.exit(main())
