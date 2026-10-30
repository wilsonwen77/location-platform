#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-GEOFENCE-DWELL-EVENTS（真 adapter/application 整合）：驅動實際 SqlSafetyStore＋evaluate_asset_geofence。

taskId: location-platform-geofence-dwell-events-20261030｜risk: L
Codex 異質複審 Major：verify_geofence_db.py 以 raw SQL 模擬、未走真 adapter。本測試以固定 digest 容器（發佈 host 埠），
用 SQLAlchemy＋RLS 情境實際呼叫 modules.safety 的 adapter/application，驗證：
  - zone_containing：ST_Contains 命中、priority 多重決選、inactive 排除、site-scope；
  - D3 門檻真接通：entry/exit_dwell 取自 zones、stay_too_long 取自 safety_rule_profiles；
  - 狀態機生產鏈：enter（entry_dwell）、dwell（stay_too_long 一次）、exit（exit_dwell）；get/save 映射＋aggregate_version 遞增；
  - 跨站防護：asset 實際 site 與輸入 site 不符 → SiteScopeDenied（Codex Major）。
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
except Exception as exc:  # noqa: BLE001
    print("DEP-FAIL sqlalchemy 不可用：%s" % exc, file=sys.stderr)
    sys.exit(3)

from scripts.evidence_output import EvidencePublishError, publish_evidence_text  # noqa: E402
from modules.safety.adapters.sql import SqlSafetyStore  # noqa: E402
from modules.safety.application import evaluate_asset_geofence  # noqa: E402
from modules.safety.api import SiteScopeDenied  # noqa: E402

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"
HOSTPORT = os.environ.get("LOC_DB_HOSTPORT", "55432")

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
SITE_A1 = "50000000-0000-0000-0000-0000000000a1"
SITE_B1 = "50000000-0000-0000-0000-0000000000b1"
ASSET_A = "a9000000-0000-0000-0000-0000000000a1"
ASSET_INACT = "a9000000-0000-0000-0000-0000000000a3"  # 位於 inactive zone 的 asset
FLOOR_A = "41000000-0000-0000-0000-0000000000a1"
ZONE_LO = "21000000-0000-0000-0000-0000000000a1"   # priority 100
ZONE_HI = "21000000-0000-0000-0000-0000000000a2"   # priority 200（重疊、應勝出）
ZONE_INACT = "21000000-0000-0000-0000-0000000000a9"  # inactive
PROF_A = "c8000000-0000-0000-0000-0000000000a1"
POLY_MAIN = "POLYGON((0 0,0 10,10 10,10 0,0 0))"   # 含 (5,5)
POLY_INACT = "POLYGON((20 20,20 30,30 30,30 20,20 20))"  # 含 (25,25)
H64 = "a" * 64
T0 = datetime(2026, 10, 30, 10, 0, 0, tzinfo=timezone.utc)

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


def main():
    cn = "loc-geofence-adapter-%d" % int(time.time())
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
        for f in sorted(MIG_DIR.glob("0*.sql")):
            rc, _, e = psql(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                record("migration 套用 " + f.name, False, (e.strip().splitlines() or ["rc=%d" % rc])[-1])
                return 1
        record("migration 全套用（含 0022）", True)

        rc, _, e = psql(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES
 ('{TA}','{INST}','tenantA','A'),('{TB}','{INST}','tenantB','B');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A1}','{INST}','{TA}','siteA1','Site A1'),('{SITE_B1}','{INST}','{TB}','siteB1','Site B1');
INSERT INTO assets (id, installation_id, tenant_id, asset_type, asset_code, name, site_id) VALUES
 ('{ASSET_A}','{INST}','{TA}','person','assetA','Asset A','{SITE_A1}'),
 ('{ASSET_INACT}','{INST}','{TA}','person','assetI','Asset I','{SITE_A1}');
INSERT INTO floors (id, installation_id, tenant_id, site_id, code, name, level_number, scale_m_per_unit) VALUES
 ('{FLOOR_A}','{INST}','{TA}','{SITE_A1}','F1','Floor A1',1,1.0);
INSERT INTO zones (id, installation_id, tenant_id, site_id, floor_id, code, name, zone_type, polygon_local,
  entry_dwell_sec, exit_dwell_sec, priority, status) VALUES
 ('{ZONE_LO}','{INST}','{TA}','{SITE_A1}','{FLOOR_A}','ZLO','Zone Lo','normal',ST_GeomFromText('{POLY_MAIN}',0),5,10,100,'active'),
 ('{ZONE_HI}','{INST}','{TA}','{SITE_A1}','{FLOOR_A}','ZHI','Zone Hi','restricted',ST_GeomFromText('{POLY_MAIN}',0),5,10,200,'active'),
 ('{ZONE_INACT}','{INST}','{TA}','{SITE_A1}','{FLOOR_A}','ZIN','Zone Inact','normal',ST_GeomFromText('{POLY_INACT}',0),5,10,300,'inactive');
INSERT INTO safety_rule_profiles (id, installation_id, tenant_id, profile_code, version, scope_type, status, rules, content_hash) VALUES
 ('{PROF_A}','{INST}','{TA}','geofence','1','tenant','active','{{"geofence":{{"stay_too_long_sec":60}}}}','{H64}');
""")
        record("seed（含重疊/inactive zones＋geofence profile stay=60）", rc == 0,
               (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        engine = create_engine(
            "postgresql+psycopg2://%s:%s@127.0.0.1:%s/%s" % (PGUSER, PGPW, HOSTPORT, PGDB),
            future=True)

        def tick(asset, site, floor, x, y, now, tenant=TA):
            """以 RLS 情境在單一交易內跑真 adapter/application，回事件決策清單。"""
            with engine.connect() as conn:
                trans = conn.begin()
                try:
                    conn.execute(text("SET LOCAL ROLE app_api"))
                    conn.execute(text("SET LOCAL app.installation_id = '%s'" % INST))
                    conn.execute(text("SET LOCAL app.tenant_id = '%s'" % tenant))
                    store = SqlSafetyStore(conn)
                    evs = evaluate_asset_geofence(store, asset_id=asset, site_id=site, floor_id=floor,
                                                  local_x=x, local_y=y, now=now)
                    trans.commit()
                    return evs
                except Exception:
                    trans.rollback()
                    raise

        def etypes(evs):
            return [(e["event_type"], e["zone_id"]) for e in evs]

        # ── 生產鏈：enter（entry_dwell 5、priority 勝出 ZONE_HI）──
        e1 = tick(ASSET_A, SITE_A1, FLOOR_A, 5, 5, T0)
        record("tick t0：候選中、未達 entry_dwell → 無事件", e1 == [])
        e2 = tick(ASSET_A, SITE_A1, FLOOR_A, 5, 5, T0 + timedelta(seconds=5))
        record("tick t0+5：enter，且 priority 勝出 ZONE_HI（非 ZONE_LO）",
               etypes(e2) == [("geofence_enter", ZONE_HI)], str(etypes(e2)))
        # ── dwell（stay_too_long=60，自 confirmed_since=t0+5 起）一次 ──
        e3 = tick(ASSET_A, SITE_A1, FLOOR_A, 5, 5, T0 + timedelta(seconds=60))
        record("tick t0+60：<65 未達久待 → 無事件", e3 == [])
        e4 = tick(ASSET_A, SITE_A1, FLOOR_A, 5, 5, T0 + timedelta(seconds=65))
        record("tick t0+65：dwell ZONE_HI（profile stay=60 真接通）一次",
               etypes(e4) == [("dwell", ZONE_HI)], str(etypes(e4)))
        e5 = tick(ASSET_A, SITE_A1, FLOOR_A, 5, 5, T0 + timedelta(seconds=130))
        record("tick t0+130：dwell 不重複", e5 == [])
        # ── exit（exit_dwell 10；先離開至圍籬外）──
        e6 = tick(ASSET_A, SITE_A1, FLOOR_A, 100, 100, T0 + timedelta(seconds=140))
        record("tick t0+140：剛離開(<exit_dwell) → 無事件", e6 == [])
        e7 = tick(ASSET_A, SITE_A1, FLOOR_A, 100, 100, T0 + timedelta(seconds=150))
        record("tick t0+150：離開滿 exit_dwell(10) → geofence_exit ZONE_HI",
               etypes(e7) == [("geofence_exit", ZONE_HI)], str(etypes(e7)))

        # ── 狀態持久化＋aggregate_version 遞增（真 get/save 映射）──
        with engine.connect() as conn:
            conn.execute(text("SET ROLE app_api"))
            conn.execute(text("SET app.installation_id = '%s'" % INST))
            conn.execute(text("SET app.tenant_id = '%s'" % TA))
            ver = conn.execute(text("SELECT aggregate_version FROM geofence_zone_state WHERE asset_id='%s'" % ASSET_A)).scalar()
            st = SqlSafetyStore(conn).get_geofence_state(ASSET_A)
        record("狀態持久化：aggregate_version 遞增（>1）", (ver or 0) > 1, "ver=%s" % ver)
        record("狀態持久化：exit 後 confirmed_zone 已清空", st is not None and st.confirmed_zone_id is None)

        # ── inactive zone 排除：asset 於 inactive 多邊形內 → 不命中、永不 enter ──
        ea = tick(ASSET_INACT, SITE_A1, FLOOR_A, 25, 25, T0)
        eb = tick(ASSET_INACT, SITE_A1, FLOOR_A, 25, 25, T0 + timedelta(seconds=30))
        record("inactive zone 排除：點在 inactive 多邊形內 → 無 enter（不命中）", ea == [] and eb == [])

        # ── 跨站防護：asset_A（屬 SITE_A1）以 SITE_B1 評估 → SiteScopeDenied ──
        denied = False
        try:
            tick(ASSET_A, SITE_B1, FLOOR_A, 5, 5, T0 + timedelta(seconds=200))
        except SiteScopeDenied:
            denied = True
        except Exception as exc:  # noqa: BLE001
            record("跨站防護：asset_A 以 SITE_B1 評估 → SiteScopeDenied", False, "非預期例外 %s" % type(exc).__name__)
        record("跨站防護：asset_A 以 SITE_B1 評估 → SiteScopeDenied（Codex Major）", denied)

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for r in results if r[1]), len(results))
        out_f = (PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-GEOFENCE-DWELL-EVENTS"
                 / "commands" / "verify-geofence-adapter-summary.txt")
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
