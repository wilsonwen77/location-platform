#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-FHIR-EGRESS-GATEWAY（真 adapter/application 整合＋DB 承重）：consent gate＋去敏＋FHIR 產出四面活證。

taskId: location-platform-fhir-egress-gateway-20261030｜risk: L
固定 digest 容器（發佈 host 埠）＋SQLAlchemy＋RLS 情境，實際呼叫 SqlEgressConsentStore＋produce_safety_flag。
四面（含故意違規活證）：
  ALLOW      ：租戶已同意（fhir_egress_consent active）＋合法事件 → 產合法 R4 Flag（過結構/profile validator）、碼對映、只帶 floor/zone/opaque。
  DENY       ：未同意（無列/active=false）→ ConsentRequired（fail-closed，紅線）；跨租戶寫 consent（tenant=B）→ RLS WITH CHECK 42501。
  DEPENDENCY ：consent 表（0023）套用；無同意＝擋而非報錯；B 看不到 A 的 consent（RLS 隔離）。
  MUTATION   ：已同意但事件夾帶原始座標/真名 → PiiLeakBlocked（去敏紅線活證）；竄改 consent tenant → 42501。
退出碼：全 PASS=0；任一 FAIL／基礎設施／依賴缺 = 非零（fail-closed，不 skip）。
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
    from sqlalchemy.exc import DBAPIError
except Exception as exc:  # noqa: BLE001
    print("DEP-FAIL sqlalchemy 不可用：%s" % exc, file=sys.stderr)
    sys.exit(3)

from scripts.evidence_output import EvidencePublishError, publish_evidence_text  # noqa: E402
from modules.integration.adapters.sql import SqlEgressConsentStore  # noqa: E402
from modules.integration.application import produce_safety_flag  # noqa: E402
from modules.integration.api import ConsentRequired  # noqa: E402
from modules.integration.fhir_flag import MappingUnavailable, PiiLeakBlocked, validate_flag  # noqa: E402

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"
HOSTPORT = os.environ.get("LOC_DB_HOSTPORT", "55433")

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
ASSET = "a9000000-0000-0000-0000-0000000000a1"
FLOOR = "41000000-0000-0000-0000-0000000000a1"
ZONE = "21000000-0000-0000-0000-0000000000a1"
AT = "2026-10-30T10:00:00+00:00"

results = []


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (" :: " + detail) if detail else ""), flush=True)


def sh(args, data=None, timeout=120):
    r = subprocess.run(args, input=data, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode, (r.stdout or ""), (r.stderr or "")


def psql(cn, body):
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


def pgcode_of(exc):
    orig = getattr(exc, "orig", None)
    return getattr(orig, "pgcode", "") or ""


def ev(**kw):
    base = {"event_type": "fall_suspected", "subject_ref": ASSET,
            "floor_id": FLOOR, "zone_id": ZONE, "occurred_at": AT}
    base.update(kw)
    return base


def main():
    cn = "loc-fhir-egress-%d" % int(time.time())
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
        record("dependency：完整套用全部 migration（%d 檔、含 0023、無排除）" % len(full),
               [f.name for f in files] == full, "缺=%s" % sorted(excl) if [f.name for f in files] != full else "")
        for f in files:
            rc, _, e = psql(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                record("migration 套用 " + f.name, False, (e.strip().splitlines() or ["rc=%d" % rc])[-1])
                return 1
        record("migration 全套用（含 0023_fhir_egress_consent）", True)

        rc, _, e = psql(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES
 ('{TA}','{INST}','tenantA','A'),('{TB}','{INST}','tenantB','B');
""")
        record("seed 兩租戶", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        engine = create_engine(
            "postgresql+psycopg2://%s:%s@127.0.0.1:%s/%s" % (PGUSER, PGPW, HOSTPORT, PGDB), future=True)

        def ctx(conn, tenant):
            conn.execute(text("SET LOCAL ROLE app_api"))
            conn.execute(text("SET LOCAL app.installation_id = '%s'" % INST))
            conn.execute(text("SET LOCAL app.tenant_id = '%s'" % tenant))

        # 0023 表存在。
        with engine.connect() as conn:
            conn.execute(text("SET ROLE app_api")); conn.execute(text("SET app.installation_id='%s'" % INST))
            conn.execute(text("SET app.tenant_id='%s'" % TA))
            exists = conn.execute(text("SELECT to_regclass('public.fhir_egress_consent') IS NOT NULL")).scalar()
        record("0023 fhir_egress_consent 表存在", bool(exists))

        # A 建 active consent；B 不建（fail-closed 預設未同意）。
        with engine.connect() as conn:
            trans = conn.begin(); ctx(conn, TA)
            conn.execute(text("INSERT INTO fhir_egress_consent (installation_id, tenant_id, scope, active, granted_at) "
                              "VALUES (app.current_installation(), app.current_tenant(), 'safety_flag', true, now())"))
            trans.commit()
        record("seed A active consent", True)

        # ── ALLOW：A 已同意 → produce 合法 Flag ──
        with engine.connect() as conn:
            trans = conn.begin(); ctx(conn, TA)
            flag = produce_safety_flag(SqlEgressConsentStore(conn), ev())
            trans.commit()
        record("ALLOW A 已同意 → 產合法 R4 Flag（validator 綠、權威碼=fall-suspected）",
               flag["resourceType"] == "Flag" and validate_flag(flag) == []
               and flag["code"]["coding"][0]["code"] == "fall-suspected")
        record("ALLOW Flag 只帶 opaque subject＋floor/zone（去敏）",
               flag["subject"]["identifier"]["value"] == ASSET
               and any(x["valueString"] == ZONE for x in flag.get("extension", [])))

        # ── DENY：B 未同意 → ConsentRequired（fail-closed 紅線）──
        denied_b = False
        with engine.connect() as conn:
            trans = conn.begin(); ctx(conn, TB)
            try:
                produce_safety_flag(SqlEgressConsentStore(conn), ev())
            except ConsentRequired:
                denied_b = True
            finally:
                trans.rollback()
        record("DENY B 未同意 → ConsentRequired（consent gate fail-closed）", denied_b)

        # A 把 consent 設 inactive → 同樣 ConsentRequired。
        with engine.connect() as conn:
            trans = conn.begin(); ctx(conn, TA)
            conn.execute(text("UPDATE fhir_egress_consent SET active=false WHERE scope='safety_flag'"))
            trans.commit()
        denied_inactive = False
        with engine.connect() as conn:
            trans = conn.begin(); ctx(conn, TA)
            try:
                produce_safety_flag(SqlEgressConsentStore(conn), ev())
            except ConsentRequired:
                denied_inactive = True
            finally:
                trans.rollback()
        record("DENY A active=false → ConsentRequired（撤回即擋）", denied_inactive)
        # 復原 A active 供後續。
        with engine.connect() as conn:
            trans = conn.begin(); ctx(conn, TA)
            conn.execute(text("UPDATE fhir_egress_consent SET active=true, granted_at=now() WHERE scope='safety_flag'"))
            trans.commit()

        # ── DENY 跨租戶：A 情境寫 consent tenant=B → RLS WITH CHECK 42501 ──
        xtenant_code = ""
        with engine.connect() as conn:
            trans = conn.begin(); ctx(conn, TA)
            try:
                conn.execute(text("INSERT INTO fhir_egress_consent (installation_id, tenant_id, scope, active, granted_at) "
                                  "VALUES (app.current_installation(), '%s', 'safety_flag', true, now())" % TB))
                trans.commit()
            except DBAPIError as exc:
                xtenant_code = pgcode_of(exc); trans.rollback()
            except Exception:  # noqa: BLE001
                trans.rollback()
        record("DENY A 寫 consent tenant=B → RLS WITH CHECK 42501", xtenant_code == "42501",
               "pgcode=" + xtenant_code)

        # RLS 隔離：B 看不到 A 的 consent。
        with engine.connect() as conn:
            trans = conn.begin(); ctx(conn, TB)
            cnt = conn.execute(text("SELECT count(*) FROM fhir_egress_consent")).scalar()
            trans.rollback()
        record("DEPENDENCY/RLS：B 看不到 A 的 consent（0）", cnt == 0, "B見=%s" % cnt)

        # ── MUTATION（去敏紅線活證）：已同意但事件夾帶座標/真名 → PiiLeakBlocked ──
        pii_coord = pii_name = False
        with engine.connect() as conn:
            trans = conn.begin(); ctx(conn, TA)
            try:
                produce_safety_flag(SqlEgressConsentStore(conn), ev(longitude=121.5))
            except PiiLeakBlocked:
                pii_coord = True
            try:
                produce_safety_flag(SqlEgressConsentStore(conn), ev(name="王小明"))
            except PiiLeakBlocked:
                pii_name = True
            trans.rollback()
        record("MUTATION 已同意但帶座標 → PiiLeakBlocked（紅線）", pii_coord)
        record("MUTATION 已同意但帶真名 → PiiLeakBlocked（紅線）", pii_name)

        # 巢狀座標＋缺碼事件（真路徑）。
        pii_nested = gap_enter = False
        with engine.connect() as conn:
            trans = conn.begin(); ctx(conn, TA)
            try:
                produce_safety_flag(SqlEgressConsentStore(conn), ev(meta={"latitude": 25.03}))
            except PiiLeakBlocked:
                pii_nested = True
            try:
                produce_safety_flag(SqlEgressConsentStore(conn), ev(event_type="geofence_enter"))
            except MappingUnavailable:
                gap_enter = True
            trans.rollback()
        record("MUTATION 已同意但帶巢狀座標 → PiiLeakBlocked（遞迴紅線）", pii_nested)
        record("缺碼 geofence_enter → MappingUnavailable（不捏碼、不產 Flag）", gap_enter)

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for r in results if r[1]), len(results))
        out_f = (PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-FHIR-EGRESS-GATEWAY"
                 / "commands" / "verify-fhir-egress-summary.txt")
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
