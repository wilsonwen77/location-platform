#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-EVENT-SUBJECT-REF（DB 層承重）：safety_events 聯盟接通對象欄四面活證（SQL 級）。

taskId: location-platform-event-subject-ref-20261030｜risk: L
延續 verify_safety_db.py 模式：固定 digest 容器、套完整 0001-00NN（排除任一＝dependency FAIL）、app_api 情境、
直接斷言 SQLSTATE／affected rows（不只看非零 exit，避免「因欄/約束不存在而假綠」）。

本卡新增（migration 0021）：
  - external_ref varchar(128)（機構自有 opaque 鍵；去敏：平台不解析、不存真名）
  - floor_id/zone_id uuid ＋ tenant-composite FK（(tenant,floor)→floors、(tenant,zone)→zones）＋ zone-needs-floor CHECK
  - subject_ref ＝ 既有 asset_id 欄（0005 已建 (tenant,asset) FK）；本驗證器一併覆蓋 subject 跨租戶防繞

四面（每面含故意違規被擋之活證＋中性/陰性對照）：
  ALLOW      ：本租戶事件帶合法 asset/floor/zone/external_ref → 成功、SELECT 回正確值
  DEPENDENCY ：舊資料（新欄全 NULL）→ 可讀、subject/floor/zone/external 皆 NULL、不報錯（向後相容）
  DENY       ：跨租戶指他人 floor/zone/asset → 複合 FK 23503（DB 層防繞，非只靠 app 檢查）
  MUTATION   ：竄改既有事件 floor/asset 指他租戶 → 23503；zone 無 floor → zone-needs-floor CHECK 23514
  （另：external_ref 超長 → 22001；RLS 跨租戶不可見）

退出碼：全 PASS=0；任一 FAIL 或基礎設施問題=非零（fail-closed）。
LOC_MIG_EXCLUDE=0021_safety_event_subject_ref.sql 可產生「置入前」可重現 red。
LOC_DB_CONTAINER 指定既有容器則不自建、不清除。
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

from scripts.evidence_output import EvidencePublishError, publish_evidence_text  # noqa: E402

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
PGUSER, PGDB, PGPW = "location", "location", "location_test_pw"

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
SITE_A1 = "50000000-0000-0000-0000-0000000000a1"
SITE_B1 = "50000000-0000-0000-0000-0000000000b1"
DEV_A = "d9000000-0000-0000-0000-0000000000a1"
DEV_B = "d9000000-0000-0000-0000-0000000000b1"
ASSET_A = "a9000000-0000-0000-0000-0000000000a1"
ASSET_B = "a9000000-0000-0000-0000-0000000000b1"
FLOOR_A = "41000000-0000-0000-0000-0000000000a1"
FLOOR_A2 = "41000000-0000-0000-0000-0000000000a2"  # 同租戶 A 的第二樓層（驗 zone⊄floor 錯配）
FLOOR_B = "41000000-0000-0000-0000-0000000000b1"
ZONE_A = "21000000-0000-0000-0000-0000000000a1"
ZONE_A2 = "21000000-0000-0000-0000-0000000000a2"  # 隸屬 FLOOR_A2（非 FLOOR_A）
ZONE_B = "21000000-0000-0000-0000-0000000000b1"
EXT_A = "org-opaque-person-A-0001"  # 機構自有 opaque 鍵（非真名；平台不解析語意）
POLY = "POLYGON((0 0,0 10,10 10,10 0,0 0))"

CTX_A = "SET LOCAL app.installation_id = '%s'; SET LOCAL app.tenant_id = '%s';" % (INST, TA)
CTX_B = "SET LOCAL app.installation_id = '%s'; SET LOCAL app.tenant_id = '%s';" % (INST, TB)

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


def run_as_api(cn, set_local, tail):
    full = "SET ROLE app_api; BEGIN; %s %s COMMIT;" % (set_local, tail)
    return sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-q",
               "-v", "ON_ERROR_STOP=1", "-tAc", full])


def sqlstate_of(err):
    for ln in err.splitlines():
        if "GOTSQLSTATE=" in ln:
            return ln.split("GOTSQLSTATE=")[1].strip()
    return ""


def deny(cn, ctx, tail, expect, name):
    """以 app_api 情境跑；斷言擲出之 SQLSTATE 精確等於 expect（非只看非零 exit）。故意違規活證。"""
    do = ("DO $$ BEGIN %s RAISE EXCEPTION 'NO_ERROR'; "
          "EXCEPTION WHEN OTHERS THEN RAISE NOTICE 'GOTSQLSTATE=%%', SQLSTATE; END $$;" % tail)
    _, _, err = run_as_api(cn, ctx, do)
    got = sqlstate_of(err)
    record(name, got == expect, "SQLSTATE=" + got + " (expect " + expect + ")")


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


def ins_event(eid, device_id, *, dedupe="k", asset_id=None, floor_id=None, zone_id=None,
              external_ref=None, status=None):
    """以 app_api 情境建事件（tenant/installation 取情境、不採信 body）。新欄選配。"""
    cols = ["id", "installation_id", "tenant_id", "device_id", "event_type", "trigger_source",
            "severity", "dedupe_key", "first_detected_at", "last_detected_at", "rule_version"]
    vals = ["'%s'" % eid, "app.current_installation()", "app.current_tenant()", "'%s'" % device_id,
            "'sos'", "'app_button'", "'critical'", "'%s'" % dedupe, "now()", "now()", "'rv1'"]
    if status:
        cols.append("status"); vals.append("'%s'" % status)
    if asset_id:
        cols.append("asset_id"); vals.append("'%s'" % asset_id)
    if floor_id:
        cols.append("floor_id"); vals.append("'%s'" % floor_id)
    if zone_id:
        cols.append("zone_id"); vals.append("'%s'" % zone_id)
    if external_ref is not None:
        cols.append("external_ref"); vals.append("'%s'" % external_ref)
    return "INSERT INTO safety_events (%s) VALUES (%s);" % (", ".join(cols), ", ".join(vals))


def main():
    external = os.environ.get("LOC_DB_CONTAINER")
    own = external is None
    cn = external or ("loc-subjectref-db-%d" % int(time.time()))
    if own:
        rc, _, err = sh(["docker", "run", "-d", "--name", cn,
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

        # dependency 承重：必須完整套用全部 migration（含 0021）；排除任一 → FAIL。
        full = [f.name for f in sorted(MIG_DIR.glob("0*.sql"))]
        excl = set(x.strip() for x in os.environ.get("LOC_MIG_EXCLUDE", "").split(",") if x.strip())
        files = [f for f in sorted(MIG_DIR.glob("0*.sql")) if f.name not in excl]
        applied = [f.name for f in files]
        if applied != full:
            record("dependency：完整套用全部 migration（無排除）", False, "缺=%s" % sorted(excl))
        else:
            record("dependency：完整套用全部 migration（%d 檔、含 0021、無排除）" % len(full), True)
        for f in files:
            rc, _, e = psql_script(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                record("migration 套用 " + f.name, False, (e.strip().splitlines() or ["rc=%d" % rc])[-1])
                return 1
        record("migration 套用（含 0021_safety_event_subject_ref）", True)

        # 0021 欄位實地存在性（避免因欄缺而假綠）。-tAc 乾淨純量輸出。
        _, out_c, _ = run_as_api(cn, "",
            "SELECT string_agg(column_name,',' ORDER BY column_name) FROM information_schema.columns "
            "WHERE table_name='safety_events' AND column_name IN ('external_ref','floor_id','zone_id');")
        record("0021 新欄齊備（external_ref,floor_id,zone_id）", last(out_c) == "external_ref,floor_id,zone_id",
               "got=" + last(out_c))

        rc, _, e = psql_script(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES
 ('{TA}','{INST}','tenantA','A'),('{TB}','{INST}','tenantB','B');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A1}','{INST}','{TA}','siteA1','Site A1'),('{SITE_B1}','{INST}','{TB}','siteB1','Site B1');
INSERT INTO devices (id, installation_id, tenant_id, site_id, device_code) VALUES
 ('{DEV_A}','{INST}','{TA}','{SITE_A1}','SN-A'),('{DEV_B}','{INST}','{TB}','{SITE_B1}','SN-B');
INSERT INTO assets (id, installation_id, tenant_id, asset_type, asset_code, name, site_id) VALUES
 ('{ASSET_A}','{INST}','{TA}','person','assetA','Asset A','{SITE_A1}'),
 ('{ASSET_B}','{INST}','{TB}','person','assetB','Asset B','{SITE_B1}');
INSERT INTO floors (id, installation_id, tenant_id, site_id, code, name, level_number, scale_m_per_unit) VALUES
 ('{FLOOR_A}','{INST}','{TA}','{SITE_A1}','F1','Floor A1',1,1.0),
 ('{FLOOR_A2}','{INST}','{TA}','{SITE_A1}','F2','Floor A2',2,1.0),
 ('{FLOOR_B}','{INST}','{TB}','{SITE_B1}','F1','Floor B1',1,1.0);
INSERT INTO zones (id, installation_id, tenant_id, site_id, floor_id, code, name, zone_type, polygon_local) VALUES
 ('{ZONE_A}','{INST}','{TA}','{SITE_A1}','{FLOOR_A}','Z1','Zone A1','normal',ST_GeomFromText('{POLY}',0)),
 ('{ZONE_A2}','{INST}','{TA}','{SITE_A1}','{FLOOR_A2}','Z2','Zone A2','normal',ST_GeomFromText('{POLY}',0)),
 ('{ZONE_B}','{INST}','{TB}','{SITE_B1}','{FLOOR_B}','Z1','Zone B1','normal',ST_GeomFromText('{POLY}',0));
""")
        record("seed 兩租戶 sites/devices/assets/floors/zones", rc == 0,
               (e.strip().splitlines() or [""])[-1] if rc != 0 else "")

        # ── ALLOW：本租戶合法 asset/floor/zone/external_ref（陰性對照＝DENY 面的正向基準）──
        rc, _, e = run_as_api(cn, CTX_A, ins_event(
            "e1000000-0000-0000-0000-0000000000a1", DEV_A, dedupe="sos|A|1",
            asset_id=ASSET_A, floor_id=FLOOR_A, zone_id=ZONE_A, external_ref=EXT_A))
        record("ALLOW A 建事件(asset_A/floor_A/zone_A/external_ref) → 成功", rc == 0,
               (e.strip().splitlines() or [""])[-1] if rc != 0 else "")
        _, sv, _ = run_as_api(cn, CTX_A,
            "SELECT coalesce(asset_id::text,'-')||'|'||coalesce(floor_id::text,'-')||'|'||"
            "coalesce(zone_id::text,'-')||'|'||coalesce(external_ref,'-') "
            "FROM safety_events WHERE id='e1000000-0000-0000-0000-0000000000a1';")
        want = "%s|%s|%s|%s" % (ASSET_A, FLOOR_A, ZONE_A, EXT_A)
        record("ALLOW SELECT 回 subject_ref(=asset)/floor/zone/external_ref 正確", last(sv) == want,
               "got=" + last(sv))

        # ── DEPENDENCY：舊資料形狀（不帶新欄）→ 可讀、新欄皆 NULL、不報錯（向後相容）──
        rc, _, e = run_as_api(cn, CTX_A, ins_event(
            "e1000000-0000-0000-0000-0000000000a2", DEV_A, dedupe="sos|A|legacy"))
        record("DEPENDENCY 建舊形狀事件(無 subject/floor/zone/external) → 成功", rc == 0,
               (e.strip().splitlines() or [""])[-1] if rc != 0 else "")
        _, dv, _ = run_as_api(cn, CTX_A,
            "SELECT (asset_id IS NULL AND floor_id IS NULL AND zone_id IS NULL AND external_ref IS NULL) "
            "FROM safety_events WHERE id='e1000000-0000-0000-0000-0000000000a2';")
        record("DEPENDENCY 舊資料新欄皆 NULL、可讀不報錯（向後相容）", last(dv) == "t", "allnull=" + last(dv))

        # ── DENY（故意違規活證、DB 層防繞）：跨租戶指他人 floor/zone/asset → 複合 FK 23503 ──
        deny(cn, CTX_A, ins_event("e1000000-0000-0000-0000-00000000de01", DEV_A, dedupe="d1",
                                  floor_id=FLOOR_B), "23503",
             "DENY A 事件指 B floor → 複合 FK (tenant,floor) 23503")
        deny(cn, CTX_A, ins_event("e1000000-0000-0000-0000-00000000de02", DEV_A, dedupe="d2",
                                  floor_id=FLOOR_A, zone_id=ZONE_B), "23503",
             "DENY A 事件指 B zone → 複合 FK (tenant,floor,zone) 23503")
        # zone⊂floor（Codex Major）：同租戶但 zone 實際隸屬 FLOOR_A2，卻綁 FLOOR_A → 複合 FK 擋錯配。
        deny(cn, CTX_A, ins_event("e1000000-0000-0000-0000-00000000de06", DEV_A, dedupe="d6",
                                  floor_id=FLOOR_A, zone_id=ZONE_A2), "23503",
             "DENY 同租戶 zone⊄floor 錯配（zone 屬 F_A2 卻綁 F_A）→ 複合 FK 23503")
        # 陰性對照：zone 正確隸屬所綁 floor → 成功。
        rc_zf, _, e_zf = run_as_api(cn, CTX_A, ins_event("e1000000-0000-0000-0000-00000000ad02", DEV_A,
                                    dedupe="d6ok", floor_id=FLOOR_A2, zone_id=ZONE_A2))
        record("zone⊂floor 陰性對照：zone 正確隸屬 floor（F_A2+Z_A2）→ 成功", rc_zf == 0,
               (e_zf.strip().splitlines() or [""])[-1] if rc_zf != 0 else "")
        deny(cn, CTX_A, ins_event("e1000000-0000-0000-0000-00000000de03", DEV_A, dedupe="d3",
                                  asset_id=ASSET_B), "23503",
             "DENY A 事件 subject 指 B asset → 複合 FK (tenant,asset) 23503")

        # ── MUTATION（竄改活證）：改既有事件 floor/asset 指他租戶 → 23503；陰性對照＝同租戶改成功 ──
        r_ok = run_as_api(cn, CTX_A,
            "WITH u AS (UPDATE safety_events SET floor_id='%s' "
            "WHERE id='e1000000-0000-0000-0000-0000000000a2' RETURNING 1) SELECT count(*) FROM u;" % FLOOR_A)
        record("MUTATION 陰性對照：同租戶改 floor_A 成功（1 列）", last(r_ok[1]) == "1", "rows=" + last(r_ok[1]))
        deny(cn, CTX_A, "UPDATE safety_events SET floor_id='%s' "
                        "WHERE id='e1000000-0000-0000-0000-0000000000a2';" % FLOOR_B, "23503",
             "MUTATION 竄改 floor 指 B → 複合 FK 23503（防繞）")
        deny(cn, CTX_A, "UPDATE safety_events SET asset_id='%s' "
                        "WHERE id='e1000000-0000-0000-0000-0000000000a2';" % ASSET_B, "23503",
             "MUTATION 竄改 subject(asset) 指 B → 複合 FK 23503（防繞）")

        # ── zone-needs-floor CHECK（0021 新約束）故意違規 → 23514 ──
        deny(cn, CTX_A, ins_event("e1000000-0000-0000-0000-00000000de04", DEV_A, dedupe="d4",
                                  zone_id=ZONE_A), "23514",
             "DENY zone 無 floor（zone-needs-floor CHECK）→ 23514")

        # ── external_ref 超長（varchar(128)）→ 22001 字串截斷 ──
        deny(cn, CTX_A, ins_event("e1000000-0000-0000-0000-00000000de05", DEV_A, dedupe="d5",
                                  external_ref="x" * 129), "22001",
             "DENY external_ref 超過 128 → 22001（長度界）")
        # external_ref 空字串（Codex Major：契約/domain/DB 一致非空）→ CHECK 23514。
        deny(cn, CTX_A, ins_event("e1000000-0000-0000-0000-00000000de07", DEV_A, dedupe="d7",
                                  external_ref=""), "23514",
             "DENY external_ref 空字串 → 非空 CHECK 23514")

        # ── RLS：B 看不到 A 帶 floor/zone 的事件（跨租戶隔離，新欄不洩漏）──
        _, bview, _ = run_as_api(cn, CTX_B,
            "SELECT count(*) FROM safety_events WHERE floor_id='%s';" % FLOOR_A)
        record("RLS：B 查不到 A 的 floor_A 事件（0；新欄不跨租戶洩漏）", last(bview) == "0", "B見A=" + last(bview))

        ok = all(r[1] for r in results)
        summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                            for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for r in results if r[1]), len(results))
        out_f = (PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-EVENT-SUBJECT-REF"
                 / "commands" / "verify-subject-ref-db-summary.txt")
        try:
            publish_evidence_text(
                out_f,
                summary + "\n產生時間(本機)：" + time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                evidence_root=PLATFORM_ROOT / "qf" / "evidence",
            )
        except EvidencePublishError as ex:
            print("WARN summary: %s" % ex, file=sys.stderr)
        print("\n" + summary, flush=True)
        return 0 if ok else 1
    finally:
        if own:
            sh(["docker", "rm", "-f", cn])


if __name__ == "__main__":
    sys.exit(main())
