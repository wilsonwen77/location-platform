#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T04 R2 認證×RLS 即時資料庫驗收（整合測試）。

證明紅線鏈：合法 token → 驗證器 → 單一 ActiveContext principal → build_context_statements
產生的 `SET LOCAL app.*` → T03 FORCE RLS 只見該租戶。情境以「真的 T04 程式碼」算出，不在測試裡重寫。

延續 verify-database.py 模式：純標準庫 + subprocess 驅動 docker/psql，固定 digest 容器、
套用 0001-0006 migration、seed 兩租戶、跑 allow/deny/fail-closed/mutation/transaction-local。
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
PLATFORM_ROOT = HERE.parents[2]  # auth -> integration -> tests -> platform
MIG_DIR = PLATFORM_ROOT / "infra" / "migrations"
sys.path.insert(0, str(PLATFORM_ROOT))

from scripts.evidence_output import EvidencePublishError, publish_evidence_text  # noqa: E402
from modules.identity import jws  # noqa: E402
from modules.identity.application import verify_access_token  # noqa: E402
from modules.identity.context import build_context_statements  # noqa: E402

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER = "location"
PGDB = "location"
PGPW = "location_test_pw"

ISS = "https://local-test-issuer.location.test"
AUD = "location-api"
SECRET = b"t04-r1-local-test-issuer-hs256-secret-DO-NOT-USE-IN-PROD"
KID = "t04-test-key-1"
NOW = 1_760_000_000
AUTHZ = 7

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
PA = "a0000000-0000-0000-0000-0000000000a1"
PB = "b0000000-0000-0000-0000-0000000000b1"
CTX_A = "c0000000-0000-0000-0000-00000000000a"
CTX_B = "c0000000-0000-0000-0000-00000000000b"


class FakeClock:
    def now_epoch(self): return NOW


class StaticSecrets:
    def secret_for(self, header): return SECRET


class NoRevocation:
    def is_revoked(self, sid, jti): return False


class FakeAuthz:
    def current_authz_version(self, **kw): return AUTHZ


def mint(installation, tenant, sub, ctx):
    claims = {
        "iss": ISS, "aud": AUD, "sub": sub, "jti": "jti-" + sub[:8], "sid": "s-" + sub[:8],
        "iat": NOW - 60, "nbf": NOW - 60, "exp": NOW + 600,
        "installation_id": installation, "brand_id": "brand-1", "tenant_id": tenant,
        "active_context_id": ctx, "organization_id": "org-1", "membership_id": "mem-" + sub[:8],
        "authz_version": AUTHZ, "acr": "urn:loc:aal1", "amr": ["pwd"],
    }
    return jws.sign({"kid": KID}, claims, SECRET)


def principal_of(token):
    return verify_access_token(
        token, expected_iss=ISS, expected_aud=AUD, secrets=StaticSecrets(),
        clock=FakeClock(), revocation=NoRevocation(), authz=FakeAuthz(),
    )


def set_local_sql(token):
    return "; ".join(build_context_statements(principal_of(token))) + ";"


results = []


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (" :: " + detail) if detail else ""), flush=True)


def sh(args, data=None, timeout=120):
    r = subprocess.run(args, input=data, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode, (r.stdout or ""), (r.stderr or "")


def psql_script(cn, text):
    return sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB,
               "-v", "ON_ERROR_STOP=1", "-f", "-"], data=text)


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


def main():
    external = os.environ.get("LOC_DB_CONTAINER")
    own = external is None
    cn = external or ("loc-t04-auth-verify-%d" % int(time.time()))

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
        record("digest 綁定（固定映像）", PINNED_DIGEST in rd, rd.strip()[:90])

        files = sorted(MIG_DIR.glob("0*.sql"))
        for f in files:
            rc, _, err = psql_script(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                record("migration 套用 " + f.name, False, (err.strip().splitlines() or ["rc=%d" % rc])[-1])
                return 1
        record("migration 0001-0006 乾淨套用", True, "%d 檔" % len(files))

        rc, _, err = psql_script(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES
 ('{TA}','{INST}','tenantA','A'),('{TB}','{INST}','tenantB','B');
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name) VALUES
 ('{PA}','{INST}','{TA}','sub-A','Alice'),
 ('{PB}','{INST}','{TB}','sub-B','Bob');
INSERT INTO active_contexts (id, installation_id, tenant_id, principal_id) VALUES
 ('{CTX_A}','{INST}','{TA}','{PA}'),
 ('{CTX_B}','{INST}','{TB}','{PB}');
""")
        record("seed 兩租戶資料", rc == 0, (err.strip().splitlines() or [""])[-1] if rc != 0 else "")

        tok_a = mint(INST, TA, PA, CTX_A)
        tok_b = mint(INST, TB, PB, CTX_B)
        sl_a = set_local_sql(tok_a)
        sl_b = set_local_sql(tok_b)
        record("真實路徑：token→驗證器→情境 SQL 產生", "app.tenant_id = '%s'" % TA in sl_a,
               sl_a.replace("\n", " ")[:120])

        _, a_cnt, _ = run_as_api(cn, sl_a, "SELECT count(*) FROM principals;")
        record("ALLOW A token→只見自己租戶 principal(1)", last(a_cnt) == "1", "A=" + last(a_cnt))
        _, b_cnt, _ = run_as_api(cn, sl_b, "SELECT count(*) FROM principals;")
        record("ALLOW B token→只見自己租戶 principal(1)", last(b_cnt) == "1", "B=" + last(b_cnt))
        _, xb, _ = run_as_api(cn, sl_a, "SELECT count(*) FROM principals WHERE id='%s';" % PB)
        record("DENY A 情境看不到 B 的 principal(0)", last(xb) == "0", "A見B=" + last(xb))
        _, noc, _ = run_as_api(cn, "", "SELECT count(*) FROM principals;")
        record("DENY 無情境→fail-closed 0 列", last(noc) == "0", "none=" + last(noc))

        sl_a_notenant = "SET LOCAL app.installation_id = '%s';" % INST
        _, m1, _ = run_as_api(cn, sl_a_notenant, "SELECT count(*) FROM principals;")
        record("MUTATION 省略 tenant 情境→0（SET LOCAL 承重）", last(m1) == "0", "缺tenant=" + last(m1))

        tl_full = ("SET ROLE app_api; BEGIN; %s SELECT count(*) FROM principals; COMMIT; "
                   "SELECT count(*) FROM principals;" % sl_a)
        _, tl, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-q", "-tAc", tl_full])
        tl_lines = [x for x in tl.strip().splitlines() if x.strip() != ""]
        record("transaction-local：COMMIT 後情境清除（內1/後0）",
               len(tl_lines) >= 2 and tl_lines[0] == "1" and tl_lines[-1] == "0", "lines=" + ",".join(tl_lines))

        disc_script = (
            "SET app.tenant_id = 'leak-tenant';\n"
            "SELECT coalesce(nullif(current_setting('app.tenant_id', true),''),'<CLEARED>');\n"
            "DISCARD ALL;\n"
            "SELECT coalesce(nullif(current_setting('app.tenant_id', true),''),'<CLEARED>');\n"
        )
        _, dc, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-q", "-tA", "-f", "-"],
                      data=disc_script)
        dc_lines = [x for x in dc.strip().splitlines() if x.strip() != ""]
        record("DISCARD ALL 歸還清場：app.tenant_id 由 leak→<CLEARED>",
               dc_lines[:1] == ["leak-tenant"] and dc_lines[-1:] == ["<CLEARED>"], "lines=" + ",".join(dc_lines))

        sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-tAc",
            "ALTER TABLE principals DISABLE ROW LEVEL SECURITY"])
        _, leak, _ = run_as_api(cn, sl_a, "SELECT count(*) FROM principals;")
        record("MUTATION 關閉 RLS→A 看到全部(>=2)（RLS 承重）",
               last(leak).isdigit() and int(last(leak)) >= 2, "關RLS後A看到=" + last(leak))

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for r in results if r[1]), len(results))
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-T04" / "commands" / "verify-auth-db-summary.txt"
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
