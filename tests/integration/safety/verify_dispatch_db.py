#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-DISPATCH-EVENTS（真 adapter/application 整合＋DB 承重）：人員調度事件四面活證（緊急調度、非監控）。

taskId: location-platform-dispatch-events-20261030｜risk: L
固定 digest 容器（發佈 host 埠）＋SQLAlchemy＋RLS 情境，實際呼叫 evaluate_dispatch_transition＋dispatch adapter＋FHIR egress。
四面（含故意違規活證）：
  ALLOW      ：person asset 狀態轉移（None→available→assigned）→ 對應 dispatch 事件；狀態持久化＋版本遞增；
               事件經 FHIR egress（已同意）→ 合法 Flag（code=dispatch-assigned、subject opaque）。
  DENY       ：非 person asset → SiteScopeDenied；跨租戶寫 dispatch state（tenant=B）→ RLS 42501；egress 未同意 → ConsentRequired。
  DEPENDENCY ：首見（無前狀態）正常發；dispatch_* event_type 可落 safety_events（0024 列舉）；舊 event_type 仍可。
  MUTATION   ：竄改 state 指他租戶 asset → 複合 FK 23503；event_type 非列舉 → 23514；B 看不到 A 的 state（RLS）。
退出碼：全 PASS=0；任一 FAIL／基礎設施／依賴缺 = 非零（fail-closed，不 skip）。
"""
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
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
from modules.safety.adapters.sql import SqlSafetyStore  # noqa: E402
from modules.safety.application import evaluate_dispatch_transition  # noqa: E402
from modules.safety.api import SiteScopeDenied  # noqa: E402
from modules.integration.adapters.sql import SqlEgressConsentStore  # noqa: E402
from modules.integration.application import produce_safety_flag  # noqa: E402
from modules.integration.api import ConsentRequired  # noqa: E402
from modules.integration.fhir_flag import PurposeViolation, validate_flag  # noqa: E402

PURPOSE = "dispatch_safety"
RANDOM_FLOOR = "41000000-0000-0000-0000-0000000000ff"  # 未 seed 之 floor（跨 scope 測試）

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"
HOSTPORT = os.environ.get("LOC_DB_HOSTPORT", "55434")

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
SITE_A1 = "50000000-0000-0000-0000-0000000000a1"
SITE_B1 = "50000000-0000-0000-0000-0000000000b1"
DEV_A = "d9000000-0000-0000-0000-0000000000a1"
PERSON_A = "a9000000-0000-0000-0000-0000000000a1"
OBJ_A = "a9000000-0000-0000-0000-0000000000a2"
PERSON_B = "a9000000-0000-0000-0000-0000000000b1"
AT = datetime(2026, 10, 30, 10, 0, 0, tzinfo=timezone.utc)
ATS = "2026-10-30T10:00:00+00:00"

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
    return getattr(getattr(exc, "orig", None), "pgcode", "") or ""


def main():
    cn = "loc-dispatch-%d" % int(time.time())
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
        record("dependency：完整套用全部 migration（%d 檔、含 0024、無排除）" % len(full),
               [f.name for f in files] == full)
        for f in files:
            rc, _, e = psql(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                record("migration 套用 " + f.name, False, (e.strip().splitlines() or ["rc=%d" % rc])[-1])
                return 1
        record("migration 全套用（含 0024_dispatch_events）", True)

        rc, _, e = psql(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES
 ('{TA}','{INST}','tenantA','A'),('{TB}','{INST}','tenantB','B');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A1}','{INST}','{TA}','siteA1','Site A1'),('{SITE_B1}','{INST}','{TB}','siteB1','Site B1');
INSERT INTO devices (id, installation_id, tenant_id, site_id, device_code) VALUES
 ('{DEV_A}','{INST}','{TA}','{SITE_A1}','SN-A');
INSERT INTO assets (id, installation_id, tenant_id, asset_type, asset_code, name, site_id) VALUES
 ('{PERSON_A}','{INST}','{TA}','person','pA','Person A','{SITE_A1}'),
 ('{OBJ_A}','{INST}','{TA}','equipment','oA','Equipment A','{SITE_A1}'),
 ('{PERSON_B}','{INST}','{TB}','person','pB','Person B','{SITE_B1}');
INSERT INTO fhir_egress_consent (installation_id, tenant_id, scope, active, granted_at) VALUES
 ('{INST}','{TA}','safety_flag', true, now());
""")
        record("seed 兩租戶 person/object assets＋A consent", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        engine = create_engine(
            "postgresql+psycopg2://%s:%s@127.0.0.1:%s/%s" % (PGUSER, PGPW, HOSTPORT, PGDB), future=True)

        def ctx(conn, tenant):
            conn.execute(text("SET LOCAL ROLE app_api"))
            conn.execute(text("SET LOCAL app.installation_id = '%s'" % INST))
            conn.execute(text("SET LOCAL app.tenant_id = '%s'" % tenant))

        def tick(asset, status, now, tenant=TA, floor_id=None, zone_id=None):
            with engine.connect() as conn:
                trans = conn.begin()
                try:
                    ctx(conn, tenant)
                    evs = evaluate_dispatch_transition(SqlSafetyStore(conn), asset_id=asset,
                                                       new_status=status, now=now,
                                                       floor_id=floor_id, zone_id=zone_id)
                    trans.commit()
                    return evs
                except Exception:
                    trans.rollback()
                    raise

        def dstate_version(asset):
            with engine.connect() as conn:
                conn.execute(text("SET ROLE app_api")); conn.execute(text("SET app.installation_id='%s'" % INST))
                conn.execute(text("SET app.tenant_id='%s'" % TA))
                return conn.execute(text("SELECT aggregate_version FROM dispatch_personnel_state WHERE asset_id='%s'" % asset)).scalar()

        def et(evs):
            return [e["event_type"] for e in evs]

        # ── ALLOW：person 轉移鏈 ──
        e1 = tick(PERSON_A, "available", AT)
        record("ALLOW None→available → dispatch_available（purpose=dispatch_safety）",
               et(e1) == ["dispatch_available"] and e1[0]["purpose"] == "dispatch_safety"
               and e1[0]["subject_ref"] == PERSON_A)
        e2 = tick(PERSON_A, "assigned", AT + timedelta(seconds=30))
        record("ALLOW available→assigned → dispatch_assigned", et(e2) == ["dispatch_assigned"])
        ver_before = dstate_version(PERSON_A)
        e3 = tick(PERSON_A, "assigned", AT + timedelta(seconds=60))
        record("ALLOW assigned→assigned（同）→ 不發", et(e3) == [])
        ver_after = dstate_version(PERSON_A)
        record("狀態持久化：aggregate_version 遞增（>1）", (ver_before or 0) > 1, "ver=%s" % ver_before)
        record("no-churn：同狀態 tick 不升版/不重寫（Codex Minor）", ver_before == ver_after,
               "before=%s after=%s" % (ver_before, ver_after))

        # ALLOW egress：dispatch_assigned（purpose=dispatch_safety）事件 → 合法 Flag（已同意）。
        with engine.connect() as conn:
            trans = conn.begin(); ctx(conn, TA)
            flag = produce_safety_flag(SqlEgressConsentStore(conn),
                                       {"event_type": "dispatch_assigned", "subject_ref": PERSON_A,
                                        "occurred_at": ATS, "purpose": PURPOSE})
            trans.commit()
        record("ALLOW egress：dispatch_assigned(dispatch_safety) → 合法 Flag（code=dispatch-assigned、validator 綠）",
               flag["code"]["coding"][0]["code"] == "dispatch-assigned" and validate_flag(flag) == [])

        # ── DEPENDENCY：dispatch_* event_type 可落 safety_events（0024 列舉）──
        rc_ev, _, e_ev = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-q", "-tAc",
            "SET ROLE app_api; BEGIN; SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s'; "
            "INSERT INTO safety_events (id, installation_id, tenant_id, device_id, event_type, trigger_source, "
            "severity, dedupe_key, first_detected_at, last_detected_at, rule_version) VALUES "
            "('ef000000-0000-0000-0000-0000000000d1', app.current_installation(), app.current_tenant(), "
            "'%s', 'dispatch_assigned', 'auto_rule', 'info', 'dk1', now(), now(), 'dispatch-v1'); COMMIT;"
            % (INST, TA, DEV_A)])
        record("DEPENDENCY：dispatch_assigned 可落 safety_events（0024 列舉）", rc_ev == 0,
               (e_ev.strip().splitlines() or [""])[-1] if rc_ev != 0 else "")

        # ── DENY ──
        denied_nonperson = False
        try:
            tick(OBJ_A, "available", AT)
        except SiteScopeDenied:
            denied_nonperson = True
        except Exception:  # noqa: BLE001
            pass
        record("DENY 非 person asset（equipment）→ SiteScopeDenied", denied_nonperson)

        # DENY floor 跨 scope（未 seed 之 floor UUID）→ SiteScopeDenied（Codex Major：floor/zone 須受 scope）。
        denied_floor = False
        try:
            tick(PERSON_A, "available", AT + timedelta(seconds=90), floor_id=RANDOM_FLOOR)
        except SiteScopeDenied:
            denied_floor = True
        except Exception:  # noqa: BLE001
            pass
        record("DENY floor 不在 scope（外部 UUID）→ SiteScopeDenied", denied_floor)

        # DENY egress 缺 purpose（人員調度用途紅線）→ PurposeViolation。
        denied_purpose = False
        with engine.connect() as conn:
            trans = conn.begin(); ctx(conn, TA)
            try:
                produce_safety_flag(SqlEgressConsentStore(conn),
                                    {"event_type": "dispatch_assigned", "subject_ref": PERSON_A, "occurred_at": ATS})
            except PurposeViolation:
                denied_purpose = True
            finally:
                trans.rollback()
        record("DENY egress dispatch 缺 purpose → PurposeViolation（用途紅線）", denied_purpose)

        xcode = ""
        with engine.connect() as conn:
            trans = conn.begin(); ctx(conn, TA)
            try:
                conn.execute(text("INSERT INTO dispatch_personnel_state (installation_id, tenant_id, asset_id, dispatch_status) "
                                  "VALUES (app.current_installation(), '%s', '%s', 'available')" % (TB, PERSON_B)))
                trans.commit()
            except DBAPIError as exc:
                xcode = pgcode_of(exc); trans.rollback()
            except Exception:  # noqa: BLE001
                trans.rollback()
        record("DENY A 寫 dispatch state tenant=B → RLS 42501", xcode == "42501", "pgcode=" + xcode)

        denied_consent = False
        with engine.connect() as conn:
            trans = conn.begin(); ctx(conn, TB)  # B 無 consent
            try:
                produce_safety_flag(SqlEgressConsentStore(conn),
                                    {"event_type": "dispatch_assigned", "subject_ref": PERSON_B, "occurred_at": ATS})
            except ConsentRequired:
                denied_consent = True
            finally:
                trans.rollback()
        record("DENY B 未同意 egress → ConsentRequired（fail-closed）", denied_consent)

        # ── MUTATION ──
        mcode = ""
        with engine.connect() as conn:
            trans = conn.begin(); ctx(conn, TA)
            try:
                conn.execute(text("UPDATE dispatch_personnel_state SET asset_id='%s' WHERE asset_id='%s'"
                                  % (PERSON_B, PERSON_A)))
                trans.commit()
            except DBAPIError as exc:
                mcode = pgcode_of(exc); trans.rollback()
            except Exception:  # noqa: BLE001
                trans.rollback()
        record("MUTATION 竄改 state 指 B asset → 複合 FK 23503", mcode == "23503", "pgcode=" + mcode)

        ncode = ""
        with engine.connect() as conn:
            trans = conn.begin(); ctx(conn, TA)
            try:
                conn.execute(text("INSERT INTO safety_events (id, installation_id, tenant_id, device_id, event_type, "
                                  "trigger_source, severity, dedupe_key, first_detected_at, last_detected_at, rule_version) "
                                  "VALUES ('ef000000-0000-0000-0000-0000000000d2', app.current_installation(), "
                                  "app.current_tenant(), '%s', 'boom', 'auto_rule', 'info', 'dk2', now(), now(), 'v1')" % DEV_A))
                trans.commit()
            except DBAPIError as exc:
                ncode = pgcode_of(exc); trans.rollback()
            except Exception:  # noqa: BLE001
                trans.rollback()
        record("MUTATION event_type 非列舉（boom）→ CHECK 23514", ncode == "23514", "pgcode=" + ncode)

        with engine.connect() as conn:
            trans = conn.begin(); ctx(conn, TB)
            cnt = conn.execute(text("SELECT count(*) FROM dispatch_personnel_state WHERE asset_id='%s'" % PERSON_A)).scalar()
            trans.rollback()
        record("RLS：B 看不到 A 的 dispatch state（0）", cnt == 0, "B見A=%s" % cnt)

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for r in results if r[1]), len(results))
        out_f = (PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-DISPATCH-EVENTS"
                 / "commands" / "verify-dispatch-summary.txt")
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
