#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T03 R2 即時資料庫驗收器。

無第三方依賴：全程以 subprocess 驅動 docker + 容器內 psql，不需 host psql、不需 python pg 套件。
固定映像由 docs/decisions/0003-postgis-image-pin.md 綁定；只認完整 sha256 digest。

預設行為：啟動一個拋棄式固定 digest 容器 → 套用 infra/migrations/*.sql → 跑驗收 → 清理 → 回報。
若設 LOC_DB_CONTAINER，則對該既有容器驗收（digest 必須吻合），不自建、不清除。

退出碼：全部 PASS = 0；任一 FAIL 或基礎設施問題 = 非零（fail-closed）。
"""
import os
import subprocess
import sys
import time
from pathlib import Path

# 不依賴 PYTHONIOENCODING：主動把輸出串流設為 UTF-8，避免在 cp950/GBK 主控台或
# 被重導到 /dev/null 時，印中文觸發 UnicodeEncodeError 而讓整個驗收假性失敗
# （final gate 重跑時不會帶 PYTHONIOENCODING）。
for _stream in ("stdout", "stderr"):
    try:
        getattr(sys, _stream).reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"
IMAGE = "postgis/postgis@" + PINNED_DIGEST
HERE = Path(__file__).resolve().parent
MIG_DIR = HERE.parent / "infra" / "migrations"
sys.path.insert(0, str(HERE.parent))

from scripts.evidence_output import (  # noqa: E402
    EvidencePublishError,
    publication_requested,
    publish_evidence_text,
)

PGUSER = "location"
PGDB = "location"
PGPW = "location_test_pw"

INST = "11111111-1111-1111-1111-111111111111"
TA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
DEV_A = "d0000000-0000-0000-0000-00000000000a"
DEV_B = "d0000000-0000-0000-0000-00000000000b"
DEV_BG = "d0000000-0000-0000-0000-0000000000bb"  # T05B device_type CHECK mutation 用（測後即刪，不污染 RLS 計數）
SITE_A = "50000000-0000-0000-0000-0000000000a1"  # 租戶 A 站點（T05A：assets.site_id 複合 FK 目標）
SITE_B = "50000000-0000-0000-0000-0000000000b1"  # 租戶 B 站點（T05A：跨租戶 site_id→23503 用）
AST_A = "a0000000-0000-0000-0000-0000000000aa"   # 租戶 A 既有資產（0007 後帶 site_id/asset_code/name）

results = []  # (name, ok, detail)


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    mark = "PASS" if ok else "FAIL"
    print(f"[{mark}] {name}" + (f" :: {detail}" if detail else ""), flush=True)


def sh(args, data=None, timeout=120):
    # 明確 UTF-8：migration SQL 含中文註解，若隨系統 locale（Windows GBK）編碼送進
    # UTF-8 的 psql 會報 "invalid byte sequence"。不依賴 PYTHONIOENCODING。
    r = subprocess.run(args, input=data, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode, (r.stdout or ""), (r.stderr or "")


def psql(cn, sql, dbname=None):
    """在容器內以 superuser 跑 SQL，-tA 回純值。回 (rc, out, err)。"""
    args = ["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", dbname or PGDB,
            "-v", "ON_ERROR_STOP=1", "-tAc", sql]
    return sh(args)


def psql_script(cn, text, dbname=None):
    args = ["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", dbname or PGDB,
            "-v", "ON_ERROR_STOP=1", "-f", "-"]
    return sh(args, data=text)


def psql_as(cn, role, sql_tail, inst=INST, tenant=None):
    """在單一交易內 SET ROLE + 以 transaction-local（SET LOCAL）設 app.* 情境，再跑 sql_tail。
    用 SET LOCAL 而非 session-scoped set_config：情境在 COMMIT 後自動清除，連線池不會把前一租戶
    的情境帶給下一請求（Codex R1 Major：transaction-local 保證）。sql_tail 需以 ; 結尾。"""
    sets = f"SET LOCAL app.installation_id='{inst}';"
    if tenant is not None:
        sets += f" SET LOCAL app.tenant_id='{tenant}';"
    full = f"SET ROLE {role}; BEGIN; {sets} {sql_tail} COMMIT;"
    # -q 抑制 SET/BEGIN/COMMIT 命令標籤，stdout 只留查詢結果（否則 last() 會抓到 "COMMIT"）。
    args = ["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-q", "-v", "ON_ERROR_STOP=1", "-tAc", full]
    return sh(args)


def wait_ready(cn, tries=60):
    for i in range(tries):
        rc, out, _ = sh(["docker", "exec", cn, "psql",
                         f"postgresql://{PGUSER}:{PGPW}@127.0.0.1:5432/{PGDB}",
                         "-tAc", "SELECT 1"])
        if rc == 0 and out.strip() == "1":
            return True
        time.sleep(1)
    return False


def main():
    external = os.environ.get("LOC_DB_CONTAINER")
    own = external is None
    cn = external or ("loc-t03-r2-verify-%d" % int(time.time()))

    if own:
        rc, _, err = sh(["docker", "run", "-d", "--name", cn,
                         "-e", f"POSTGRES_USER={PGUSER}",
                         "-e", f"POSTGRES_PASSWORD={PGPW}",
                         "-e", f"POSTGRES_DB={PGDB}", IMAGE])
        if rc != 0:
            print("INFRA-FAIL 無法啟動容器: " + err.strip(), file=sys.stderr)
            return 2
    try:
        if not wait_ready(cn):
            print("INFRA-FAIL 容器未就緒", file=sys.stderr)
            return 2

        # 0) digest 綁定
        rc, out, _ = sh(["docker", "inspect", "-f", "{{.Image}}", cn])
        imgid = out.strip()
        rc2, rd, _ = sh(["docker", "image", "inspect", "-f", "{{json .RepoDigests}}", imgid])
        record("digest 綁定（容器映像＝固定 digest）", PINNED_DIGEST in rd,
               "RepoDigests=" + rd.strip()[:120])

        # 1) 版本
        _, sv, _ = psql(cn, "show server_version")
        _, gis, _ = psql(cn, "SELECT extversion FROM pg_extension WHERE extname='postgis'")
        record("PostgreSQL 18.6（精確 major.minor）", sv.strip().split()[0] == "18.6" if sv.strip() else False, "server_version=" + sv.strip())
        record("PostGIS 3.6.4", gis.strip() == "3.6.4", "extversion=" + gis.strip())

        # 2) 套用 migration（乾淨 DB）
        files = sorted(MIG_DIR.glob("0*.sql"))
        applied_ok = True
        for f in files:
            rc, _, err = psql_script(cn, f.read_text(encoding="utf-8"))
            if rc != 0:
                applied_ok = False
                record("migration 套用 " + f.name, False, err.strip().splitlines()[-1] if err.strip() else "rc=%d" % rc)
                break
        record("全部 migration 乾淨套用", applied_ok, "%d 檔" % len(files))
        if not applied_ok:
            return 1

        # 3) 關鍵表存在
        _, tct, _ = psql(cn, "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_name IN ('installations','tenants','sites','devices','device_capabilities','sensor_readings','safety_events','audit_log','outbox')")
        record("核心表建立齊全（>=9）", tct.strip().isdigit() and int(tct.strip()) >= 9, "count=" + tct.strip())

        # 4) 角色非 superuser/非 bypassrls
        _, roles, _ = psql(cn, "SELECT count(*) FROM pg_roles WHERE rolname IN ('app_owner','app_api','app_worker') AND (rolsuper OR rolbypassrls)")
        record("角色皆非 superuser/非 BYPASSRLS", roles.strip() == "0", "違反數=" + roles.strip())

        # 5) 所有含 tenant_id 的租戶資料表 FORCE RLS。全域能力字典與角色範本
        # 沒有 tenant_id，不能誤套客戶隔離，也不能被算成漏開 RLS。
        _, norls, _ = psql(cn, "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relkind IN ('r','p') AND EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid=c.oid AND a.attname='tenant_id' AND a.attnum>0 AND NOT a.attisdropped) AND NOT (c.relrowsecurity AND c.relforcerowsecurity)")
        record("所有租戶資料表 ENABLE+FORCE RLS", norls.strip() == "0", "未強制數=" + norls.strip())

        # seed
        rc, _, err = psql_script(cn, f"""
INSERT INTO installations (id, code, display_name) VALUES ('{INST}','inst1','I1');
INSERT INTO tenants (id, installation_id, code, display_name) VALUES
 ('{TA}','{INST}','tenantA','A'),('{TB}','{INST}','tenantB','B');
INSERT INTO sites (id, installation_id, tenant_id, code, name) VALUES
 ('{SITE_A}','{INST}','{TA}','SITE-A','Site A'),('{SITE_B}','{INST}','{TB}','SITE-B','Site B');
INSERT INTO assets (id, installation_id, tenant_id, site_id, asset_type, asset_code, name) VALUES
 ('{AST_A}','{INST}','{TA}','{SITE_A}','person','AST-A','Asset A');
INSERT INTO devices (id, installation_id, tenant_id, site_id, device_code) VALUES
 ('{DEV_A}','{INST}','{TA}','{SITE_A}','SN-A'),('{DEV_B}','{INST}','{TB}','{SITE_B}','SN-B');
""")
        # T05A ALLOW：同租戶 asset 帶合法 site_id（0007 契約欄位）寫入成功＝地基可用。
        # T05B ALLOW：devices 同時帶 site_id（複合 FK (tenant_id,site_id)）＋ device_code（原 serial 改名）＝0008 字典欄位；device_type/status 走 DEFAULT。
        record("seed 兩租戶資料（含 sites A/B、asset 帶 site_id/asset_code/name＝0007；devices 帶 site_id/device_code＝0008 契約欄位，ALLOW）",
               rc == 0, err.strip().splitlines()[-1] if rc != 0 and err.strip() else "")

        # ── T05A 欄位對齊斷言：sites/assets 已具契約（Base_Site/Base_Asset）欄位 ──
        def has_col(tbl, col):
            _, o, _ = psql(cn, f"SELECT count(*) FROM information_schema.columns WHERE table_name='{tbl}' AND column_name='{col}'")
            return o.strip() == "1"
        sites_cols = ["name", "site_type", "timezone", "status", "row_version", "updated_at"]
        miss_s = [c for c in sites_cols if not has_col("sites", c)]
        record("T05A sites 具契約欄位（name/site_type/timezone/status/row_version/updated_at）",
               not miss_s, "缺=" + ",".join(miss_s) if miss_s else "全具")
        assets_cols = ["site_id", "asset_code", "name", "home_zone_id", "criticality", "metadata", "status", "updated_at", "deleted_at", "row_version"]
        miss_a = [c for c in assets_cols if not has_col("assets", c)]
        record("T05A assets 具契約欄位（site_id/asset_code/name/criticality/status/row_version…）",
               not miss_a, "缺=" + ",".join(miss_a) if miss_a else "全具")
        # 舊欄位名已不存在（rename 生效）
        record("T05A rename 生效（assets.code/sites.display_name 已不存在）",
               (not has_col("assets", "code")) and (not has_col("sites", "display_name")), "")

        # ── T05A 資料字典長度收斂斷言（R3，Wilson 2026-10-17 定案 C：長度收斂；boundary/FK 另案）──
        def collen(tbl, col):
            _, o, _ = psql(cn, f"SELECT character_maximum_length FROM information_schema.columns WHERE table_name='{tbl}' AND column_name='{col}'")
            return o.strip()
        want = [("sites", "code", "32"), ("sites", "name", "120"), ("assets", "name", "120"), ("assets", "asset_type", "24")]
        badlen = ["%s.%s=%s!=%s" % (t, c, collen(t, c), w) for t, c, w in want if collen(t, c) != w]
        record("T05A 欄位長度符合字典（sites.code=32/name=120、assets.name=120/asset_type=24）",
               not badlen, "不符=" + ",".join(badlen) if badlen else "全符")

        # ── T05B devices 欄位對齊斷言：devices 已具資料字典 §4.2 欄位（migration 0008）──
        dev_cols = ["device_code", "hardware_model", "site_id", "device_type", "hardware_rev",
                    "firmware_version", "identity_key_id", "status", "last_seen_at", "updated_at", "row_version"]
        miss_d = [c for c in dev_cols if not has_col("devices", c)]
        record("T05B devices 具字典 §4.2 欄位（device_code/site_id/device_type/status/hardware_model/row_version…）",
               not miss_d, "缺=" + ",".join(miss_d) if miss_d else "全具")
        # rename 生效（serial/model 不存在）＋ asset_id 過渡保留（Wilson 判斷點③）
        record("T05B devices rename 生效（serial/model 不存在、asset_id 過渡保留）",
               (not has_col("devices", "serial")) and (not has_col("devices", "model")) and has_col("devices", "asset_id"), "")
        dev_want = [("devices", "device_code", "64"), ("devices", "hardware_model", "80"),
                    ("devices", "device_type", "24"), ("devices", "status", "20"), ("devices", "identity_key_id", "128"),
                    ("devices", "hardware_rev", "32"), ("devices", "firmware_version", "32")]
        dev_badlen = ["%s.%s=%s!=%s" % (t, c, collen(t, c), w) for t, c, w in dev_want if collen(t, c) != w]
        record("T05B devices 欄位長度符合字典（device_code=64/hardware_model=80/device_type=24/status=20/identity_key_id=128/hardware_rev=32/firmware_version=32）",
               not dev_badlen, "不符=" + ",".join(dev_badlen) if dev_badlen else "全符")
        _, didx, _ = psql(cn, "SELECT count(*) FROM pg_indexes WHERE tablename='devices' AND indexname='idx_devices_site_type_status'")
        record("T05B devices 索引 idx_devices_site_type_status 存在", didx.strip() == "1", "count=" + didx.strip())
        # devices_tenant_id_id_key（device_capabilities 複合 FK 目標）未被 0008 動到
        _, uqid, _ = psql(cn, "SELECT count(*) FROM pg_constraint WHERE conrelid='public.devices'::regclass AND conname='devices_tenant_id_id_key' AND contype='u'")
        record("T05B UNIQUE(tenant_id,id) 未動（devices_tenant_id_id_key 仍在）", uqid.strip() == "1", "count=" + uqid.strip())

        # ── T05B devices §4.2 完整對齊補強（Codex R1 Major#2）：NOT NULL／DEFAULT／型別／UNIQUE(device_code)／status·row_version CHECK／device_type 全枚舉 ──
        def is_nn(tbl, col):
            _, o, _ = psql(cn, f"SELECT is_nullable FROM information_schema.columns WHERE table_name='{tbl}' AND column_name='{col}'")
            return o.strip() == "NO"
        nn_want = ["site_id", "device_code", "device_type", "status", "updated_at", "row_version", "created_at", "id", "installation_id", "tenant_id"]
        nn_bad = [c for c in nn_want if not is_nn("devices", c)]
        record("T05B devices NOT NULL 齊（site_id/device_code/device_type/status/updated_at/row_version…）",
               not nn_bad, "非NN=" + ",".join(nn_bad) if nn_bad else "全NN")
        # 可空欄位確為可空（asset_id 過渡保留＝可空；hardware_* / firmware / identity_key / last_seen 可空）
        nullable_want = ["asset_id", "hardware_model", "hardware_rev", "firmware_version", "identity_key_id", "last_seen_at"]
        nullable_bad = [c for c in nullable_want if is_nn("devices", c)]
        record("T05B devices 可空欄位正確（asset_id 過渡/hardware_*/firmware/identity_key/last_seen 皆可空）",
               not nullable_bad, "誤設NN=" + ",".join(nullable_bad) if nullable_bad else "全可空")

        def coldef(tbl, col):
            _, o, _ = psql(cn, f"SELECT column_default FROM information_schema.columns WHERE table_name='{tbl}' AND column_name='{col}'")
            return o.strip()
        dt_def, st_def, rv_def = coldef("devices", "device_type"), coldef("devices", "status"), coldef("devices", "row_version")
        # rv_def 用精確比對（Codex R2：startswith('1') 會把 '10' 誤判為 '1'）
        record("T05B devices DEFAULT 正確（device_type='simulator'、status='provisioning'、row_version=1）",
               dt_def.startswith("'simulator'") and st_def.startswith("'provisioning'") and rv_def == "1",
               f"device_type={dt_def} status={st_def} row_version={rv_def}")
        # DEFAULT 行為：seed 未給 device_type/status → 應落在預設值
        _, seedv, _ = psql(cn, f"SELECT device_type||','||status FROM devices WHERE id='{DEV_A}'")
        record("T05B devices DEFAULT 行為（seed 未給 → simulator/provisioning）", seedv.strip() == "simulator,provisioning", "DEV_A=" + seedv.strip())

        def coltype(tbl, col):
            _, o, _ = psql(cn, f"SELECT data_type FROM information_schema.columns WHERE table_name='{tbl}' AND column_name='{col}'")
            return o.strip()
        type_want = [("site_id", "uuid"), ("asset_id", "uuid"), ("last_seen_at", "timestamp with time zone"),
                     ("updated_at", "timestamp with time zone"), ("created_at", "timestamp with time zone"),
                     ("row_version", "integer"), ("device_code", "character varying"),
                     ("device_type", "character varying"), ("status", "character varying")]
        type_bad = ["%s=%s!=%s" % (c, coltype("devices", c), t) for c, t in type_want if coltype("devices", c) != t]
        record("T05B devices 欄位型別符合字典（uuid/timestamptz/integer/varchar）", not type_bad, "不符=" + ",".join(type_bad) if type_bad else "全符")

        # device_type 全 8 枚舉皆可寫（allow-set，子交易內做、RAISE 回滾不留列）
        _, _, enum_e = psql(cn, f"""DO $$
DECLARE t text; n int := 0;
BEGIN
  BEGIN
    FOREACH t IN ARRAY ARRAY['mobile','ble_tag','ble_gateway','wifi_gateway','uwb_tag','uwb_anchor','cellular_tracker','simulator'] LOOP
      INSERT INTO devices (installation_id, tenant_id, site_id, device_code, device_type)
      VALUES ('{INST}','{TA}','{SITE_A}','DEV-ENUM-'||t, t);
      n := n + 1;
    END LOOP;
    RAISE EXCEPTION 'ROLLBACK_SENTINEL';
  EXCEPTION WHEN raise_exception THEN NULL;  -- 8 筆插入隨子交易回滾、不留列
  END;
  RAISE NOTICE 'ENUM_OK=%', n;
END $$;""")
        record("T05B devices device_type 8 枚舉全可寫（allow-set，測後回滾不留列）", "ENUM_OK=8" in enum_e,
               enum_e.strip().splitlines()[-1] if enum_e.strip() else "")

        # UNIQUE(tenant_id,device_code) 承重：同租戶重複 device_code → 23505（證 rename 後唯一覆蓋 device_code）
        _, _, uq_e = psql(cn, f"""DO $$ BEGIN
 INSERT INTO devices (installation_id, tenant_id, site_id, device_code)
 VALUES ('{INST}','{TA}','{SITE_A}','SN-A');
 EXCEPTION WHEN unique_violation THEN RAISE NOTICE 'GOT=%', SQLSTATE; END $$;""")
        record("T05B devices UNIQUE(tenant_id,device_code) 承重（同租戶重複 device_code → 23505）", "GOT=23505" in uq_e,
               uq_e.strip().splitlines()[-1] if uq_e.strip() else "")
        # per-tenant（非全域）唯一：租戶 B 用租戶 A 已存在的 device_code 'SN-A' 應可寫（證 UNIQUE 是 (tenant_id,device_code) 不是全域）；測後 DELETE 保 RLS 計數 B=1（Codex R2）
        rc_pt, _, e_pt = psql_script(cn, f"""
INSERT INTO devices (id, installation_id, tenant_id, site_id, device_code)
VALUES ('d0000000-0000-0000-0000-0000000000cc','{INST}','{TB}','{SITE_B}','SN-A');
""")
        psql(cn, "DELETE FROM devices WHERE id='d0000000-0000-0000-0000-0000000000cc'")
        record("T05B devices UNIQUE 為 per-tenant 非全域（租戶 B 可用租戶 A 的 device_code 'SN-A' → rc0）", rc_pt == 0,
               "跨租戶同 device_code 寫入 rc=%d（應=0；非0代表誤設全域 UNIQUE）%s" % (rc_pt, ("" if rc_pt == 0 else " :: " + (e_pt.strip().splitlines() or [""])[-1])))

        # status / row_version CHECK 承重（直接拒絕，非法值 → 23514；不留列）
        _, _, st_e = psql(cn, f"""DO $$ BEGIN
 INSERT INTO devices (installation_id, tenant_id, site_id, device_code, status)
 VALUES ('{INST}','{TA}','{SITE_A}','DEV-STBAD','bogus_status');
 EXCEPTION WHEN check_violation THEN RAISE NOTICE 'GOT=%', SQLSTATE; END $$;""")
        record("T05B devices status CHECK 承重（非法 status → 23514）", "GOT=23514" in st_e,
               st_e.strip().splitlines()[-1] if st_e.strip() else "")
        _, _, rv_e = psql(cn, f"""DO $$ BEGIN
 INSERT INTO devices (installation_id, tenant_id, site_id, device_code, row_version)
 VALUES ('{INST}','{TA}','{SITE_A}','DEV-RVBAD', 0);
 EXCEPTION WHEN check_violation THEN RAISE NOTICE 'GOT=%', SQLSTATE; END $$;""")
        record("T05B devices row_version CHECK 承重（row_version=0 → 23514）", "GOT=23514" in rv_e,
               rv_e.strip().splitlines()[-1] if rv_e.strip() else "")

        # ── T05A 故意違規承重證明（QF-08）：三道，皆留 SQLSTATE ──
        # (1) DENY 23502：assets 不帶 site_id（NOT NULL）→ not_null_violation。
        _, _, e_nn = psql(cn, f"""DO $$ BEGIN
 INSERT INTO assets (installation_id, tenant_id, asset_type, asset_code, name)
 VALUES ('{INST}','{TA}','person','AST-NN','No Site');
 EXCEPTION WHEN not_null_violation THEN RAISE NOTICE 'GOT=%', SQLSTATE; END $$;""")
        record("T05A DENY assets 缺 site_id → 23502（NOT NULL 承重）", "GOT=23502" in e_nn,
               e_nn.strip().splitlines()[-1] if e_nn.strip() else "")
        # (2) DENY 23503：租戶 A 的 asset 指向租戶 B 的 site（複合 FK (tenant_id,site_id)）→ fk 找不到。
        _, _, e_fk = psql(cn, f"""DO $$ BEGIN
 INSERT INTO assets (installation_id, tenant_id, site_id, asset_type, asset_code, name)
 VALUES ('{INST}','{TA}','{SITE_B}','person','AST-XT','Cross Tenant Site');
 EXCEPTION WHEN foreign_key_violation THEN RAISE NOTICE 'GOT=%', SQLSTATE; END $$;""")
        record("T05A DENY 跨租戶 site_id（A 的 asset 指 B 的 site）→ 23503（複合 FK 承重）", "GOT=23503" in e_fk,
               e_fk.strip().splitlines()[-1] if e_fk.strip() else "")
        # (3) MUTATION：證「migration 0007 安裝的」asset_type CHECK 承重（Codex R1 Major#1 修正）。
        #  承重證明＝三件事同時成立，缺一不可，且全針對 migration 的具名約束、測試不自建 CHECK：
        #   (a) baseline：出廠（migration 安裝）的 CHECK 在位時 'bogus' 即被擋 23514；
        #   (b) DROP 該具名約束 rc 必須=0 —— 約束確實存在才 drop 得掉（原約束缺失會在此露餡、不假綠）；
        #   (c) 移除後同一 'bogus' 寫得進（rc=0）＝行為翻轉，證明剛移除的那個約束就是承重者。
        _, _, e_base = psql(cn, f"""DO $$ BEGIN
 INSERT INTO assets (installation_id, tenant_id, site_id, asset_type, asset_code, name)
 VALUES ('{INST}','{TA}','{SITE_A}','bogus','AST-BG0','BG0');
 EXCEPTION WHEN check_violation THEN RAISE NOTICE 'GOT=%', SQLSTATE; END $$;""")
        rc_drop, _, e_drop = psql(cn, "ALTER TABLE assets DROP CONSTRAINT assets_asset_type_check")
        rc_open, _, _ = psql_script(cn, f"""
INSERT INTO assets (id, installation_id, tenant_id, site_id, asset_type, asset_code, name)
VALUES ('a0000000-0000-0000-0000-0000000000b0','{INST}','{TA}','{SITE_A}','bogus','AST-BOGUS','Bogus');
""")
        record("T05A MUTATION asset_type CHECK 承重（出廠擋 23514 ＋ DROP 具名約束 rc0 ＋ 移除後寫進 rc0）",
               ("GOT=23514" in e_base) and rc_drop == 0 and rc_open == 0,
               "baseline=%s drop_rc=%d(%s) open_rc=%d" % (
                   (e_base.strip().splitlines()[-1] if e_base.strip() else "無23514"),
                   rc_drop, ("ok" if rc_drop == 0 else (e_drop.strip().splitlines()[-1] if e_drop.strip() else "drop失敗")),
                   rc_open))

        # ── T05B devices 故意違規承重證明（QF-08）：三道，皆留 SQLSTATE；照 T05A 模式、不自建 CHECK ──
        # (1) DENY 23502：devices 不帶 site_id（NOT NULL）→ not_null_violation。
        _, _, d_nn = psql(cn, f"""DO $$ BEGIN
 INSERT INTO devices (installation_id, tenant_id, device_code)
 VALUES ('{INST}','{TA}','DEV-NN');
 EXCEPTION WHEN not_null_violation THEN RAISE NOTICE 'GOT=%', SQLSTATE; END $$;""")
        record("T05B DENY devices 缺 site_id → 23502（NOT NULL 承重）", "GOT=23502" in d_nn,
               d_nn.strip().splitlines()[-1] if d_nn.strip() else "")
        # (2) DENY 23503：租戶 A 的 device 指向租戶 B 的 site（複合 FK (tenant_id,site_id)）→ fk 找不到。
        _, _, d_fk = psql(cn, f"""DO $$ BEGIN
 INSERT INTO devices (installation_id, tenant_id, site_id, device_code)
 VALUES ('{INST}','{TA}','{SITE_B}','DEV-XT');
 EXCEPTION WHEN foreign_key_violation THEN RAISE NOTICE 'GOT=%', SQLSTATE; END $$;""")
        record("T05B DENY 跨租戶 site_id（A 的 device 指 B 的 site）→ 23503（複合 FK 承重）", "GOT=23503" in d_fk,
               d_fk.strip().splitlines()[-1] if d_fk.strip() else "")
        # (3) MUTATION：證「migration 0008 安裝的」device_type CHECK 承重（照 T05A baseline 三合一、測試不自建 CHECK）：
        #   (a) baseline：出廠（migration 安裝）CHECK 在位時 'bogus' 即被擋 23514；
        #   (b) DROP 具名約束 devices_device_type_check rc 必須=0（約束確實存在才 drop 得掉、原缺失會在此露餡）；
        #   (c) 移除後同一 'bogus' 寫得進（rc=0）＝行為翻轉，證明剛移除者即承重者。
        #   最後 DELETE 清掉持久化的 bogus device，避免污染後面 devices RLS 計數（A=1/B=1）。
        _, _, d_base = psql(cn, f"""DO $$ BEGIN
 INSERT INTO devices (installation_id, tenant_id, site_id, device_code, device_type)
 VALUES ('{INST}','{TA}','{SITE_A}','DEV-BG0','bogus');
 EXCEPTION WHEN check_violation THEN RAISE NOTICE 'GOT=%', SQLSTATE; END $$;""")
        rc_ddrop, _, e_ddrop = psql(cn, "ALTER TABLE devices DROP CONSTRAINT devices_device_type_check")
        rc_dopen, _, _ = psql_script(cn, f"""
INSERT INTO devices (id, installation_id, tenant_id, site_id, device_code, device_type)
VALUES ('{DEV_BG}','{INST}','{TA}','{SITE_A}','DEV-BOGUS','bogus');
""")
        psql(cn, f"DELETE FROM devices WHERE id='{DEV_BG}'")  # 清掉 bogus，保後續 RLS 計數乾淨
        record("T05B MUTATION device_type CHECK 承重（出廠擋 23514 ＋ DROP 具名約束 rc0 ＋ 移除後寫進 rc0）",
               ("GOT=23514" in d_base) and rc_ddrop == 0 and rc_dopen == 0,
               "baseline=%s drop_rc=%d(%s) open_rc=%d" % (
                   (d_base.strip().splitlines()[-1] if d_base.strip() else "無23514"),
                   rc_ddrop, ("ok" if rc_ddrop == 0 else (e_ddrop.strip().splitlines()[-1] if e_ddrop.strip() else "drop失敗")),
                   rc_dopen))

        # 6) ALLOW 同租戶寫入
        rc, _, err = psql_script(cn, f"""
INSERT INTO device_capabilities (installation_id, tenant_id, device_id, capability_code, source)
VALUES ('{INST}','{TA}','{DEV_A}','input.sos_button','provisioning');
""")
        record("ALLOW 同租戶 capability 寫入（superuser 建基線）", rc == 0, "")

        # 6b) ALLOW：以 app_api（非 owner、transaction-local 情境）同租戶寫入，證明真實角色路徑可用
        rc6b, _, e6b = psql_as(cn, "app_api",
                               f"INSERT INTO device_capabilities (installation_id, tenant_id, device_id, capability_code, source) VALUES ('{INST}','{TA}','{DEV_A}','temperature.ambient','provisioning');",
                               tenant=TA)
        record("ALLOW app_api 同租戶寫入（transaction-local）", rc6b == 0, (e6b.strip().splitlines()[-1] if rc6b != 0 and e6b.strip() else ""))

        # 7) DENY 23503 跨租戶複合 FK
        _, sqlstate, _ = psql(cn, f"""DO $$ BEGIN
 INSERT INTO device_capabilities (installation_id, tenant_id, device_id, capability_code, source)
 VALUES ('{INST}','{TA}','{DEV_B}','motion.accelerometer','provisioning');
 RAISE EXCEPTION 'NO_ERROR';
 EXCEPTION WHEN foreign_key_violation THEN RAISE NOTICE 'SQLSTATE=%', SQLSTATE;
 WHEN others THEN RAISE NOTICE 'OTHER=%', SQLSTATE; END $$;""")
        # NOTICE 走 stderr
        _, _, fkerr = psql(cn, f"""DO $$ BEGIN
 INSERT INTO device_capabilities (installation_id, tenant_id, device_id, capability_code, source)
 VALUES ('{INST}','{TA}','{DEV_B}','motion.gyroscope','provisioning');
 EXCEPTION WHEN foreign_key_violation THEN RAISE NOTICE 'GOTSQLSTATE=%', SQLSTATE; END $$;""")
        record("DENY 跨租戶複合 FK = 23503", "GOTSQLSTATE=23503" in fkerr, fkerr.strip().splitlines()[-1] if fkerr.strip() else "")

        # 8) RLS 跨租戶：A 情境見 1、B 情境見 1、無情境 0
        _, a_cnt, _ = psql_as(cn, "app_api", "SELECT count(*) FROM devices;", tenant=TA)
        _, b_cnt, _ = psql_as(cn, "app_api", "SELECT count(*) FROM devices;", tenant=TB)
        _, no_cnt, _ = psql_as(cn, "app_api", "SELECT count(*) FROM devices;")  # 無 tenant GUC
        def last(s):
            xs = [x for x in s.strip().splitlines() if x.strip() != ""]
            return xs[-1] if xs else ""
        record("RLS：tenant A 只見自己(1)", last(a_cnt) == "1", "A=" + last(a_cnt))
        record("RLS：tenant B 只見自己(1)", last(b_cnt) == "1", "B=" + last(b_cnt))
        record("RLS fail-closed：無情境 0 列", last(no_cnt) == "0", "none=" + last(no_cnt))

        # 8c) transaction-local：SET LOCAL 情境於 COMMIT 後自動清除（交易內見 1、交易後見 0）→ 連線池不洩漏
        _, tl, _ = sh(["docker", "exec", "-i", cn, "psql", "-U", PGUSER, "-d", PGDB, "-q", "-tAc",
                       f"SET ROLE app_api; BEGIN; SET LOCAL app.installation_id='{INST}'; SET LOCAL app.tenant_id='{TA}'; SELECT count(*) FROM devices; COMMIT; SELECT count(*) FROM devices;"])
        tl_lines = [x for x in tl.strip().splitlines() if x.strip() != ""]
        record("transaction-local：情境於 COMMIT 後清除（內1/後0）",
               len(tl_lines) >= 2 and tl_lines[0] == "1" and tl_lines[-1] == "0", "lines=" + ",".join(tl_lines))

        # 9) append-only：app_api 對 sensor_readings 無 UPDATE/DELETE 權（grant 層）
        _, _, uperr = psql_as(cn, "app_api", "UPDATE sensor_readings SET unit_code='x';", tenant=TA)
        record("append-only：app_api UPDATE sensor_readings 被拒（grant）", ("permission denied" in uperr or "denied for" in uperr), last(uperr))

        # 9b) append-only trigger：連 superuser（繞過 RLS、見得到列）UPDATE sos_transmissions 也被 trigger 擋（0A000）
        seid = "e5000000-0000-0000-0000-0000000000e5"
        psql_script(cn, f"""
INSERT INTO safety_events (id, installation_id, tenant_id, device_id, event_type, trigger_source, severity, dedupe_key, first_detected_at, last_detected_at, rule_version)
VALUES ('{seid}','{INST}','{TA}','{DEV_A}','sos','app_button','critical','dk-append-only',now(),now(),'rv-1');
INSERT INTO sos_transmissions (installation_id, tenant_id, safety_event_id, device_id, client_event_id, attempt_no, transport, state, payload_hash)
VALUES ('{INST}','{TA}','{seid}','{DEV_A}','c0000000-0000-0000-0000-0000000000c1',1,'http','queued','{'0'*64}');
""")
        _, _, trigerr = psql(cn, "UPDATE sos_transmissions SET state='failed'")
        record("append-only trigger：sos_transmissions UPDATE 被擋（連 superuser，trigger 0A000）",
               ("append-only" in trigerr or "0A000" in trigerr), last(trigerr))
        _, _, trigdel = psql(cn, "DELETE FROM sos_transmissions")
        record("append-only trigger：sos_transmissions DELETE 被擋（連 superuser）",
               ("append-only" in trigdel or "0A000" in trigdel), last(trigdel))

        # 10) 分區 pruning：查單月只掃該月分區
        _, plan, _ = psql(cn, "EXPLAIN (COSTS OFF) SELECT * FROM sensor_readings WHERE sampled_at >= '2026-10-05 00:00:00+00' AND sampled_at < '2026-10-06 00:00:00+00'")
        record("分區 pruning：只命中 2026_10", ("sensor_readings_2026_10" in plan) and ("sensor_readings_2026_11" not in plan), "plan 含 2026_11=" + str("sensor_readings_2026_11" in plan))

        # 11) 兩月份 fixture 寫入 + 各落對應分區
        rc, _, err = psql_script(cn, f"""
INSERT INTO sensor_readings (installation_id,tenant_id,device_id,event_id,capability_code,reading_type,unit_code,sequence_no,sampled_at,time_quality,data_quality,source_version)
VALUES
 ('{INST}','{TA}','{DEV_A}','e1111111-1111-1111-1111-111111111111','temperature.ambient','scalar','C',1,'2026-10-15 08:00:00+00','trusted','good','sim-1'),
 ('{INST}','{TA}','{DEV_A}','e2222222-2222-2222-2222-222222222222','temperature.ambient','scalar','C',2,'2026-11-15 08:00:00+00','trusted','good','sim-1');
""")
        _, o10, _ = psql(cn, "SELECT count(*) FROM sensor_readings_2026_10")
        _, o11, _ = psql(cn, "SELECT count(*) FROM sensor_readings_2026_11")
        record("兩月 fixture 分流正確(10月=1,11月=1)", rc == 0 and o10.strip() == "1" and o11.strip() == "1", f"oct={o10.strip()} nov={o11.strip()}")

        # 12) detach/retention 可重播
        rc1, _, e1 = psql(cn, "ALTER TABLE sensor_readings DETACH PARTITION sensor_readings_2026_10")
        _, remain, _ = psql(cn, "SELECT count(*) FROM sensor_readings")
        rc2, _, e2 = psql(cn, "DROP TABLE sensor_readings_2026_10")
        record("分區 detach + retention drop 可重播", rc1 == 0 and rc2 == 0 and remain.strip() == "1",
               f"detach_rc={rc1} drop_rc={rc2} parent_after_detach={remain.strip()}")

        # 13) MUTATION：移除複合 FK → 跨租戶插入應改為成功（證明該 FK 是承重判斷）
        psql(cn, "ALTER TABLE device_capabilities DROP CONSTRAINT device_capabilities_tenant_id_device_id_fkey")
        rc, _, err = psql_script(cn, f"""
INSERT INTO device_capabilities (installation_id, tenant_id, device_id, capability_code, source)
VALUES ('{INST}','{TA}','{DEV_B}','motion.mutation','provisioning');
""")
        record("MUTATION 複合 FK 可偵測（移除後跨租戶插入變成功）", rc == 0,
               "移除 FK 後插入 rc=%d（應=0 代表守衛確實擋著）" % rc)

        # 14) MUTATION：關閉 devices RLS → app_api 跨租戶看得到（證明 RLS 是承重判斷）
        psql(cn, "ALTER TABLE devices DISABLE ROW LEVEL SECURITY")
        _, bsee, _ = psql_as(cn, "app_api", "SELECT count(*) FROM devices;", tenant=TB)
        record("MUTATION RLS 可偵測（關閉後 B 情境看得到全部>=2）", last(bsee).isdigit() and int(last(bsee)) >= 2,
               "關閉 RLS 後 B 看到=" + last(bsee))

        # 一般驗收只預覽，不動 Git 追蹤中的正式 evidence；發布必須明確帶參數。
        # T05B 路徑保留，避免誤覆 T03/T05A accepted 的 verify-db-summary.txt。
        out_f = HERE.parent / "qf" / "evidence" / "PLATFORM-T05B" / "commands" / "verify-db-summary.txt"
        record(
            "summary 證據模式",
            True,
            "explicit publish" if publication_requested() else "preview only; repository unchanged",
        )

        ok = all(r[1] for r in results)
        summary = "\n".join(("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")) for n, o, d in results)
        summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for r in results if r[1]), len(results))
        try:
            publish_evidence_text(
                out_f,
                summary,
                evidence_root=HERE.parent / "qf" / "evidence",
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
