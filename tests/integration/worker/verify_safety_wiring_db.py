#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-LIVE-WIRING-DEV：定位 tick→安全事件自動觸發 真 DB 四面活證（dev）。

taskId: location-platform-live-wiring-dev-20261031｜risk: L
frozen intent sha256: 8666df6fff45dc5f9591a5192501bebba6eb54f5c44328387879466770230617

兩層驗證（誠實標示層級）：
 A) wire_geofence_for_asset 直呼（wire-function 層；精確控 now 時序、直接 seed is_latest 室內估算＋zone）：
    ALLOW enter／exit／idempotent（重放同事件→23505→DuplicateOpenEvent、event_id==dedupe_key==uuid5）／
    ISOLATION（跨租戶 B：RLS 濾掉 A 估算→回 []、A 事件不變，非 SiteScopeDenied）／gate（旗標 off helper）。
 B) run_tick 整合層（旗標 on）：manual 室內觀測兩 tick→自動產 geofence_enter；旗標 off 回歸（產估算不產事件）；
    wiring 故障→估算仍保留（子 SAVEPOINT 隔離）。
退出碼：全 PASS=0；任一 FAIL／基礎設施=非零（fail-closed）。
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
sys.path.insert(0, str(PLATFORM_ROOT / "apps" / "worker" / "src"))

try:
    from sqlalchemy import create_engine, text
except Exception as exc:  # noqa: BLE001
    print("DEP-FAIL sqlalchemy 不可用：%s" % exc, file=sys.stderr)
    sys.exit(3)

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"
HOSTPORT = os.environ.get("LOC_WIRING_DB_HOSTPORT", "55447")

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
PA = "a0000000-0000-0000-0000-0000000000a1"
PB = "a0000000-0000-0000-0000-0000000000b1"
SITE_A1 = "50000000-0000-0000-0000-0000000000a1"
SITE_B1 = "50000000-0000-0000-0000-0000000000b1"
FLOOR_A = "41000000-0000-0000-0000-0000000000a1"
ZONE_HI = "21000000-0000-0000-0000-0000000000a2"
ASSET_A = "a7000000-0000-0000-0000-0000000000a1"   # A1，直呼測試
ASSET_E = "a7000000-0000-0000-0000-0000000000e1"   # A1，run_tick E2E
DEV_A = "d7000000-0000-0000-0000-0000000000a1"
DEV_E = "d7000000-0000-0000-0000-0000000000e1"
PROF_RULE = "c0000000-0000-0000-0000-0000000000a1"  # safety_rule_profiles
PROF_POS_A = "b0000000-0000-0000-0000-0000000000a1"  # position_profiles（run_tick 用）
OBS_A = "95000000-0000-0000-0000-0000000000a1"       # ASSET_A 來源觀測（device 導出）
EST_A = "e5000000-0000-0000-0000-0000000000a1"       # ASSET_A 直接 seed 之 is_latest 估算
POLY_MAIN = "POLYGON((0 0,0 10,10 10,10 0,0 0))"     # 含 (5,5)
H64 = "a" * 64
T0 = datetime(2026, 10, 15, 0, 0, 0, tzinfo=timezone.utc)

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


def iso(dt):
    return dt.isoformat()


def main():
    cn = "loc-wiring-%d" % int(time.time())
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
        record("dependency：完整套用全部 migration（%d 檔）" % len(full), True)

        rc, _, e = psql(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES ('{TA}','{INST}','tA','A'),('{TB}','{INST}','tB','B');
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name) VALUES
 ('{PA}','{INST}','{TA}','sub-a','A'),('{PB}','{INST}','{TB}','sub-b','B');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A1}','{INST}','{TA}','sA1','SA1'),('{SITE_B1}','{INST}','{TB}','sB1','SB1');
INSERT INTO floors (id, installation_id, tenant_id, site_id, code, name, level_number, scale_m_per_unit) VALUES
 ('{FLOOR_A}','{INST}','{TA}','{SITE_A1}','F1','Floor A1',1,1.0);
INSERT INTO zones (id, installation_id, tenant_id, site_id, floor_id, code, name, zone_type, polygon_local, entry_dwell_sec, exit_dwell_sec, priority, status) VALUES
 ('{ZONE_HI}','{INST}','{TA}','{SITE_A1}','{FLOOR_A}','ZHI','Zone Hi','restricted',ST_GeomFromText('{POLY_MAIN}',0),5,10,200,'active');
INSERT INTO safety_rule_profiles (id, installation_id, tenant_id, profile_code, version, scope_type, status, rules, content_hash) VALUES
 ('{PROF_RULE}','{INST}','{TA}','geofence','1','tenant','active','{{"geofence":{{"stay_too_long_sec":60}}}}','{H64}');
INSERT INTO assets (id, installation_id, tenant_id, site_id, asset_code, name, asset_type) VALUES
 ('{ASSET_A}','{INST}','{TA}','{SITE_A1}','AST-A','Asset A','equipment'),
 ('{ASSET_E}','{INST}','{TA}','{SITE_A1}','AST-E','Asset E2E','equipment');
INSERT INTO devices (id, installation_id, tenant_id, site_id, device_code) VALUES
 ('{DEV_A}','{INST}','{TA}','{SITE_A1}','SN-A'),('{DEV_E}','{INST}','{TA}','{SITE_A1}','SN-E');
INSERT INTO position_profiles (id, installation_id, tenant_id, site_id, name, version, status, approved_by, parameters) VALUES
 ('{PROF_POS_A}','{INST}','{TA}','{SITE_A1}','profA',1,'active','{PA}','{{}}'::jsonb);
-- ASSET_A 來源觀測（供 wire 導出 device_id）＋直接 seed is_latest 室內估算 (5,5)@FLOOR_A。
INSERT INTO observation_batches (id, installation_id, tenant_id, device_id, sent_at, sequence_start, sequence_end, item_count, payload_sha256) VALUES
 ('ba000000-0000-0000-0000-0000000000a1','{INST}','{TA}','{DEV_A}','{iso(T0)}',0,0,1,repeat('a',64));
INSERT INTO observations (id, installation_id, tenant_id, site_id, batch_id, device_id, asset_id, sequence_no, source_type, observed_at, floor_id, local_x, local_y, accuracy_m, simulated) VALUES
 ('{OBS_A}','{INST}','{TA}','{SITE_A1}','ba000000-0000-0000-0000-0000000000a1','{DEV_A}','{ASSET_A}',0,'uwb_range','{iso(T0)}','{FLOOR_A}',5,5,2.0,false);
INSERT INTO position_estimates (id, installation_id, tenant_id, site_id, asset_id, estimated_at, source_type, source_observation_ids, profile_id, profile_version, floor_id, local_x, local_y, quality_score, quality_band, simulated, is_latest) VALUES
 ('{EST_A}','{INST}','{TA}','{SITE_A1}','{ASSET_A}','{iso(T0)}','uwb_range', ARRAY['{OBS_A}']::uuid[], '{PROF_POS_A}',1,'{FLOOR_A}',5,5,90,'good',false,true);
""")
        record("seed：zone(5,5 含)/rule/asset/device/來源觀測/is_latest 室內估算", rc == 0, (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        engine = create_engine("postgresql+psycopg2://%s:%s@127.0.0.1:%s/%s" % (PGUSER, PGPW, HOSTPORT, PGDB), future=True)
        from worker.safety_wiring import wire_geofence_for_asset, safety_wiring_enabled  # noqa: E402

        CTX_A = "SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s'; SET LOCAL app.site_ids='%s';" % (INST, TA, SITE_A1)
        CTX_B = "SET LOCAL app.installation_id='%s'; SET LOCAL app.tenant_id='%s'; SET LOCAL app.site_ids='%s';" % (INST, TB, SITE_B1)

        def move_estimate(x, y):
            # 以 superuser（psql）更新估算座標＝模擬「下一輪位置更新」；app_api 無 position_estimates UPDATE 權（故不在情境內改）。
            psql(cn, "UPDATE position_estimates SET local_x=%d, local_y=%d WHERE id='%s';" % (x, y, EST_A))

        def wire(ctx, asset, site, now_dt):
            with engine.connect() as conn:
                tr = conn.begin()
                try:
                    conn.execute(text("SET LOCAL ROLE app_api"))
                    for stmt in [s for s in ctx.split(";") if s.strip()]:
                        conn.execute(text(stmt))
                    out = wire_geofence_for_asset(conn, asset, site, iso(now_dt))
                    tr.commit()
                    return out
                except Exception:
                    tr.rollback()
                    raise

        def ev_count(etype=None):
            q = "SELECT count(*) FROM safety_events WHERE event_type LIKE 'geofence%'"
            if etype:
                q = "SELECT count(*) FROM safety_events WHERE event_type='%s'" % etype
            return psql_scalar(cn, q)[1]

        # ── A) wire 直呼：ALLOW enter（候選→確認）──
        e0 = wire(CTX_A, ASSET_A, SITE_A1, T0)
        record("ALLOW t0：候選中、未達 entry_dwell(5) → 無事件", e0 == [], "produced=%s" % e0)
        e1 = wire(CTX_A, ASSET_A, SITE_A1, T0 + timedelta(seconds=6))
        record("ALLOW t0+6：達 entry_dwell → 自動產 geofence_enter（ZONE_HI、subject=asset）落 safety_events",
               len(e1) == 1 and e1[0]["event_type"] == "geofence_enter" and e1[0]["zone_id"] == ZONE_HI, "produced=%s" % e1)
        row = psql_scalar(cn, "SELECT event_type||'|'||COALESCE(asset_id::text,'')||'|'||COALESCE(zone_id::text,'')||'|'||trigger_source FROM safety_events WHERE event_type='geofence_enter'")[1]
        record("ALLOW 落庫驗：geofence_enter asset=ASSET_A zone=ZONE_HI trigger=auto_rule",
               row == "geofence_enter|%s|%s|auto_rule" % (ASSET_A, ZONE_HI), "row=%s" % row)

        # ── idempotent：重入不重複（狀態機已確認＋dedupe）──
        e1b = wire(CTX_A, ASSET_A, SITE_A1, T0 + timedelta(seconds=7))
        record("IDEMPOTENT：已確認後重入 → 不再產 enter、safety_events geofence_enter 仍 1",
               ev_count("geofence_enter") == "1", "cnt=%s produced=%s" % (ev_count("geofence_enter"), e1b))

        # ── exit：移出圍籬（更新估算座標至 (100,100)）→ 候選離開→確認離開 geofence_exit ──
        move_estimate(100, 100)  # 模擬位置更新：移出圍籬
        e2 = wire(CTX_A, ASSET_A, SITE_A1, T0 + timedelta(seconds=20))
        record("exit t0+20：剛離開(<exit_dwell 10) → 無事件", e2 == [], "produced=%s" % e2)
        e3 = wire(CTX_A, ASSET_A, SITE_A1, T0 + timedelta(seconds=35))
        record("exit t0+35：離開滿 exit_dwell(10) → 自動產 geofence_exit", len(e3) == 1 and e3[0]["event_type"] == "geofence_exit", "produced=%s" % e3)

        # ── ISOLATION：跨租戶 B 情境接線 A asset → RLS 使 A 之估算不可見→回 []、且 A 不新增事件（不誤觸）──
        a_events_before = psql_scalar(cn, "SELECT count(*) FROM safety_events WHERE asset_id='%s'" % ASSET_A)[1]
        iso_out = wire(CTX_B, ASSET_A, SITE_A1, T0 + timedelta(seconds=40))
        a_events_after = psql_scalar(cn, "SELECT count(*) FROM safety_events WHERE asset_id='%s'" % ASSET_A)[1]
        record("ISOLATION：B 情境接線 A asset → 回 []（RLS 濾掉 A 估算）且 A 事件數不變（跨租戶不誤觸）",
               iso_out == [] and a_events_before == a_events_after, "out=%s before=%s after=%s" % (iso_out, a_events_before, a_events_after))

        # ── gate：旗標預設 off ──
        record("gate：預設未設 LOC_ENABLE_SAFETY_WIRING → safety_wiring_enabled()=False（正式啟用紅線）",
               safety_wiring_enabled() is False)
        os.environ["LOC_ENABLE_SAFETY_WIRING"] = "1"
        record("gate：設 LOC_ENABLE_SAFETY_WIRING=1 → True", safety_wiring_enabled() is True)

        # ── B) run_tick E2E（旗標 on）：manual 室內觀測兩 tick → tick→wiring 自動產 enter ──
        from worker.positioning_tick import run_tick_for_tenant  # noqa: E402
        from worker.db import make_worker_engine  # noqa: E402
        weng = make_worker_engine("postgresql+psycopg2://%s:%s@127.0.0.1:%s/%s" % (PGUSER, PGPW, HOSTPORT, PGDB))
        # 兩筆室內觀測分兩批 seed、分兩 tick 消費（確保兩次估算→兩次 evaluate 跨 entry_dwell；單 tick 會一次吃光致只評估一次）。
        psql(cn, f"""
INSERT INTO observation_batches (id, installation_id, tenant_id, device_id, sent_at, sequence_start, sequence_end, item_count, payload_sha256) VALUES
 ('ba000000-0000-0000-0000-0000000000e1','{INST}','{TA}','{DEV_E}','{iso(T0)}',0,0,1,repeat('e',64));
INSERT INTO observations (id, installation_id, tenant_id, site_id, batch_id, device_id, asset_id, sequence_no, source_type, observed_at, floor_id, local_x, local_y, accuracy_m, simulated) VALUES
 ('95000000-0000-0000-0000-0000000000e1','{INST}','{TA}','{SITE_A1}','ba000000-0000-0000-0000-0000000000e1','{DEV_E}','{ASSET_E}',0,'uwb_range','{iso(T0)}','{FLOOR_A}',5,5,2.0,false);
""")
        r1 = run_tick_for_tenant(weng, INST, TA, iso(T0))                         # tick1：obs@t0→estimate@t0（候選）
        psql(cn, f"""
INSERT INTO observation_batches (id, installation_id, tenant_id, device_id, sent_at, sequence_start, sequence_end, item_count, payload_sha256) VALUES
 ('ba000000-0000-0000-0000-0000000000e2','{INST}','{TA}','{DEV_E}','{iso(T0 + timedelta(seconds=6))}',1,1,1,repeat('f',64));
INSERT INTO observations (id, installation_id, tenant_id, site_id, batch_id, device_id, asset_id, sequence_no, source_type, observed_at, floor_id, local_x, local_y, accuracy_m, simulated) VALUES
 ('95000000-0000-0000-0000-0000000000e2','{INST}','{TA}','{SITE_A1}','ba000000-0000-0000-0000-0000000000e2','{DEV_E}','{ASSET_E}',1,'uwb_range','{iso(T0 + timedelta(seconds=6))}','{FLOOR_A}',5,5,2.0,false);
""")
        r2 = run_tick_for_tenant(weng, INST, TA, iso(T0 + timedelta(seconds=6)))  # tick2：obs@t0+6→estimate@t0+6（entry_dwell 達→enter）
        e2e = psql_scalar(cn, "SELECT count(*) FROM safety_events WHERE event_type='geofence_enter' AND asset_id='%s'" % ASSET_E)[1]
        record("E2E run_tick（旗標 on）：manual 室內觀測兩 tick → 自動產 ASSET_E geofence_enter（tick→wiring 真路徑）",
               e2e == "1", "cnt=%s" % e2e)

        # ── M2 真冪等活證：以 SqlSafetyStore 重放「同 build_geofence_event」→ 第二次 23505→DuplicateOpenEvent；event_id==dedupe_key==uuid5 ──
        import uuid as _uuid  # noqa: E402
        from modules.safety.adapters.sql import SqlSafetyStore  # noqa: E402
        from modules.safety.api import DuplicateOpenEvent  # noqa: E402
        from modules.safety.domain import build_geofence_event  # noqa: E402
        from worker.safety_wiring import _NS  # noqa: E402
        # ── M2 身分（承重、觀察 wiring 實際落庫）：查 ALLOW t0+6 由 wire 真正落庫之 ASSET_A geofence_enter 列，
        #    斷言其 id、dedupe_key 等於「獨立計算」之 uuid5(asset,type,zone,occurred)＝證 wiring 確以此確定性身分落庫（非測試自填）。
        occ_enter = iso(T0 + timedelta(seconds=6))
        expect_enter_id = str(_uuid.uuid5(_NS, "%s:%s:%s:%s" % (ASSET_A, "geofence_enter", ZONE_HI, occ_enter)))
        idrow = psql_scalar(cn, "SELECT id||'|'||dedupe_key FROM safety_events WHERE event_type='geofence_enter' AND asset_id='%s'" % ASSET_A)[1]
        record("M2 身分（承重）：wiring 實際落庫之 geofence_enter id==dedupe_key==獨立算 uuid5(asset,type,zone,occurred)",
               idrow == "%s|%s" % (expect_enter_id, expect_enter_id), "row=%s expect=%s" % (idrow, expect_enter_id))
        # ── open-dedupe（非 PK）：不同 event_id、相同 dedupe_key、同 tenant+type → 命中 open-dedupe 唯一索引 ──
        occ = iso(T0 + timedelta(seconds=300))
        eid_idem = str(_uuid.uuid5(_NS, "%s:%s:%s:%s" % (ASSET_E, "geofence_enter", ZONE_HI, occ)))
        eid_other = str(_uuid.uuid5(_NS, "DIFFERENT-ID-SAME-DEDUPE:%s" % occ))  # 不同 id、同 dedupe_key
        ev_identity = build_geofence_event("geofence_enter", DEV_E, eid_idem, occ, "geofence-v1", eid_idem,
                                           asset_id=ASSET_E, floor_id=FLOOR_A, zone_id=ZONE_HI)
        open_dedupe_blocked = {"v": None}
        with engine.connect() as conn:
            tr = conn.begin()
            try:
                conn.execute(text("SET LOCAL ROLE app_api"))
                for stmt in [s for s in CTX_A.split(";") if s.strip()]:
                    conn.execute(text(stmt))
                store = SqlSafetyStore(conn)
                store.insert_open_event(ev_identity)     # 第一次（id=eid_idem, dedupe=eid_idem）成功
                # 第二筆：不同 event_id、相同 dedupe_key（＋同 tenant＋同 event_type）→ 命中 open-dedupe 唯一索引（非主鍵）。
                ev_dup = build_geofence_event("geofence_enter", DEV_E, eid_idem, occ, "geofence-v1", eid_other,
                                              asset_id=ASSET_E, floor_id=FLOOR_A, zone_id=ZONE_HI)
                try:
                    store.insert_open_event(ev_dup)
                    open_dedupe_blocked["v"] = False
                except DuplicateOpenEvent:
                    open_dedupe_blocked["v"] = True
                tr.commit()
            except Exception:
                tr.rollback()
                raise
        record("M2 冪等：不同 event_id、相同 dedupe_key（同 tenant+type）→ DuplicateOpenEvent＝命中 open-dedupe 唯一索引（非 PK）",
               open_dedupe_blocked["v"] is True)
        # 僅第一筆（eid_idem）落庫；第二筆被 open-dedupe 擋、eid_other 不存在。
        kept = psql_scalar(cn, "SELECT count(*) FROM safety_events WHERE id='%s'" % eid_idem)[1]
        notkept = psql_scalar(cn, "SELECT count(*) FROM safety_events WHERE id='%s'" % eid_other)[1]
        record("M2 冪等：open-dedupe 下僅首筆落庫（eid_idem=1、eid_other=0，不重複）", kept == "1" and notkept == "0", "kept=%s other=%s" % (kept, notkept))

        # ── M3a run_tick 旗標 OFF 回歸：產估算但不產任何事件（與原行為一致）──
        os.environ.pop("LOC_ENABLE_SAFETY_WIRING", None)
        psql(cn, f"""
INSERT INTO assets (id, installation_id, tenant_id, site_id, asset_code, name, asset_type) VALUES
 ('a7000000-0000-0000-0000-00000000ff01','{INST}','{TA}','{SITE_A1}','AST-OFF','Asset Off','equipment');
INSERT INTO devices (id, installation_id, tenant_id, site_id, device_code) VALUES
 ('d7000000-0000-0000-0000-00000000ff01','{INST}','{TA}','{SITE_A1}','SN-OFF');
INSERT INTO observation_batches (id, installation_id, tenant_id, device_id, sent_at, sequence_start, sequence_end, item_count, payload_sha256) VALUES
 ('ba000000-0000-0000-0000-00000000ff01','{INST}','{TA}','d7000000-0000-0000-0000-00000000ff01','{iso(T0)}',0,0,1,repeat('9',64));
INSERT INTO observations (id, installation_id, tenant_id, site_id, batch_id, device_id, asset_id, sequence_no, source_type, observed_at, floor_id, local_x, local_y, accuracy_m, simulated) VALUES
 ('95000000-0000-0000-0000-00000000ff01','{INST}','{TA}','{SITE_A1}','ba000000-0000-0000-0000-00000000ff01','d7000000-0000-0000-0000-00000000ff01','a7000000-0000-0000-0000-00000000ff01',0,'uwb_range','{iso(T0)}','{FLOOR_A}',5,5,2.0,false);
""")
        run_tick_for_tenant(weng, INST, TA, iso(T0))
        off_est = psql_scalar(cn, "SELECT count(*) FROM position_estimates WHERE asset_id='a7000000-0000-0000-0000-00000000ff01'")[1]
        off_ev = psql_scalar(cn, "SELECT count(*) FROM safety_events WHERE asset_id='a7000000-0000-0000-0000-00000000ff01'")[1]
        record("M3a 旗標 OFF 回歸：run_tick 仍產估算(1) 但不產任何事件(0)＝與原定位行為一致", off_est == "1" and off_ev == "0", "est=%s ev=%s" % (off_est, off_ev))
        os.environ["LOC_ENABLE_SAFETY_WIRING"] = "1"

        # ── M3b wiring 故障→估算仍保留（子 SAVEPOINT 隔離；monkeypatch 注入接線例外）──
        import worker.positioning_tick as _pt  # noqa: E402
        _orig_wire = _pt.wire_geofence_for_asset

        def _boom(*a, **k):
            raise RuntimeError("injected-wiring-failure")
        _pt.wire_geofence_for_asset = _boom
        try:
            psql(cn, f"""
INSERT INTO assets (id, installation_id, tenant_id, site_id, asset_code, name, asset_type) VALUES
 ('a7000000-0000-0000-0000-00000000fa01','{INST}','{TA}','{SITE_A1}','AST-FAIL','Asset Fail','equipment');
INSERT INTO devices (id, installation_id, tenant_id, site_id, device_code) VALUES
 ('d7000000-0000-0000-0000-00000000fa01','{INST}','{TA}','{SITE_A1}','SN-FAIL');
INSERT INTO observation_batches (id, installation_id, tenant_id, device_id, sent_at, sequence_start, sequence_end, item_count, payload_sha256) VALUES
 ('ba000000-0000-0000-0000-00000000fa01','{INST}','{TA}','d7000000-0000-0000-0000-00000000fa01','{iso(T0)}',0,0,1,repeat('8',64));
INSERT INTO observations (id, installation_id, tenant_id, site_id, batch_id, device_id, asset_id, sequence_no, source_type, observed_at, floor_id, local_x, local_y, accuracy_m, simulated) VALUES
 ('95000000-0000-0000-0000-00000000fa01','{INST}','{TA}','{SITE_A1}','ba000000-0000-0000-0000-00000000fa01','d7000000-0000-0000-0000-00000000fa01','a7000000-0000-0000-0000-00000000fa01',0,'uwb_range','{iso(T0)}','{FLOOR_A}',5,5,2.0,false);
""")
            rfail = run_tick_for_tenant(weng, INST, TA, iso(T0))
        finally:
            _pt.wire_geofence_for_asset = _orig_wire
        fail_est = psql_scalar(cn, "SELECT count(*) FROM position_estimates WHERE asset_id='a7000000-0000-0000-0000-00000000fa01'")[1]
        skipped_wiring = any("safety_wiring" in s.get("reason", "") for s in rfail.get("skipped", []))
        record("M3b wiring 故障→估算仍保留(1)＋skipped 記接線失敗（子 SAVEPOINT 隔離、估算不丟）",
               fail_est == "1" and skipped_wiring, "est=%s skipped=%s" % (fail_est, rfail.get("skipped")))

        weng.dispose()

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for r in results if r[1]), len(results))
        summary += ("結論：位置更新自動經 tick→wiring 產圍籬事件（復用既有 evaluate_asset_geofence）；去敏只帶 subject/zone/time；"
                    "冪等不重複（open-dedupe 非 PK）；跨租戶 RLS 濾掉估算→回 []、不誤觸；旗標 gate（預設 off＝正式啟用紅線）。dev 測試庫；正式啟用須 Wilson「正式啟用」。\n")
        out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-LIVE-WIRING-DEV" / "commands" / "verify-safety-wiring-summary.txt"
        try:
            from scripts.evidence_output import EvidencePublishError, publish_evidence_text  # noqa: E402
            publish_evidence_text(out_f, summary + "產生時間(本機)：" + time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                                  evidence_root=PLATFORM_ROOT / "qf" / "evidence")
        except Exception as ex:  # noqa: BLE001
            print("WARN summary: %s" % ex, file=sys.stderr)
        print("\n" + summary, flush=True)
        return 0 if ok else 1
    finally:
        if engine is not None:
            engine.dispose()
        os.environ.pop("LOC_ENABLE_SAFETY_WIRING", None)
        sh(["docker", "rm", "-f", cn])


if __name__ == "__main__":
    sys.exit(main())
