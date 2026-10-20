-- PLATFORM-T05B migration 0008：devices 對齊資料字典 §4.2。只碰 devices 一表。
-- Wilson 2026-10-20 核可（凍結意圖 PLATFORM-T05B-DEVICES-RECONCILE-20261017，3 判斷點全採）：
--   ① serial→device_code ＋ varchar(128→64)；② device_type varchar(24) NOT NULL DEFAULT 'simulator'
--      CHECK(8 值)；③ asset_id 本輪保留（綁定模型移字典 §4.4 另案）。
-- devices 無 HTTP 契約（generated 無 Base_Device）＝純字典驅動、不對外開端點。
-- 既有約束/索引名已於固定 digest 真庫（套 0001-0007）以 pg_constraint/pg_indexes 實測確認（非憑猜）：
--   devices_tenant_id_id_key(u)（device_capabilities 複合 FK 目標，不動）、devices_tenant_id_serial_key(u)
--   （rename serial→device_code 後名 cosmetic、索引定義自動更新為 (tenant_id, device_code)）、
--   devices_installation_id_tenant_id_fkey(f)、devices_tenant_id_asset_id_fkey(f)、devices_pkey(p)；
--   devices 原無 CHECK 約束（本檔新增的 device_type/status/row_version CHECK 由 PG 具名 devices_<col>_check）。
-- 本環境無既有資料（每次拋棄式容器乾淨套用）；site_id「先可空再 SET NOT NULL」為帶資料環境的防禦寫法，乾淨庫為 no-op。
-- 不動 UNIQUE(tenant_id,id)、不動 RLS policy、不碰 sites/assets/其他表。

-- ── 識別碼與型號（rename＋收斂長度）───────────────────────────
ALTER TABLE devices RENAME COLUMN serial TO device_code;       -- 字典 §4.2：device_code
ALTER TABLE devices ALTER COLUMN device_code TYPE varchar(64); -- 128→64（空表安全收斂）
ALTER TABLE devices RENAME COLUMN model TO hardware_model;     -- 字典 §4.2：hardware_model
ALTER TABLE devices ALTER COLUMN hardware_model TYPE varchar(80);

-- ── 站點歸屬（複合租戶 FK）─────────────────────────────────────
ALTER TABLE devices ADD COLUMN site_id uuid;                   -- 先可空（本環境無既有資料）
ALTER TABLE devices ALTER COLUMN site_id SET NOT NULL;
ALTER TABLE devices ADD FOREIGN KEY (tenant_id, site_id) REFERENCES sites (tenant_id, id);

-- ── 裝置分類／韌體／身分／狀態（字典 §4.2）──────────────────────
ALTER TABLE devices ADD COLUMN device_type varchar(24) NOT NULL DEFAULT 'simulator'
  CHECK (device_type IN ('mobile','ble_tag','ble_gateway','wifi_gateway','uwb_tag','uwb_anchor','cellular_tracker','simulator'));
ALTER TABLE devices ADD COLUMN hardware_rev varchar(32);
ALTER TABLE devices ADD COLUMN firmware_version varchar(32);
ALTER TABLE devices ADD COLUMN identity_key_id varchar(128);
ALTER TABLE devices ADD COLUMN status varchar(20) NOT NULL DEFAULT 'provisioning'
  CHECK (status IN ('provisioning','active','offline','revoked','retired'));
ALTER TABLE devices ADD COLUMN last_seen_at timestamptz;
ALTER TABLE devices ADD COLUMN updated_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE devices ADD COLUMN row_version integer NOT NULL DEFAULT 1 CHECK (row_version > 0);

CREATE INDEX idx_devices_site_type_status ON devices (tenant_id, site_id, device_type, status);
-- 保留 asset_id 不動（過渡；綁定模型移字典 §4.4 另案）。
-- UNIQUE(tenant_id,device_code) 由原 UNIQUE(tenant_id,serial) rename 後覆蓋（名 devices_tenant_id_serial_key cosmetic、已實測確認）。

-- ── 回滾（rollback，不屬自動套用；帶資料環境執行前須評估）───────────────────
-- DROP INDEX IF EXISTS idx_devices_site_type_status;
-- ALTER TABLE devices DROP COLUMN row_version, DROP COLUMN updated_at, DROP COLUMN last_seen_at,
--   DROP COLUMN status, DROP COLUMN identity_key_id, DROP COLUMN firmware_version,
--   DROP COLUMN hardware_rev, DROP COLUMN device_type;
-- ALTER TABLE devices DROP CONSTRAINT devices_tenant_id_site_id_fkey;  -- FK 自動命名
-- ALTER TABLE devices ALTER COLUMN site_id DROP NOT NULL;
-- ALTER TABLE devices DROP COLUMN site_id;
-- ALTER TABLE devices ALTER COLUMN hardware_model TYPE varchar(128);
-- ALTER TABLE devices RENAME COLUMN hardware_model TO model;
-- ALTER TABLE devices ALTER COLUMN device_code TYPE varchar(128);
-- ALTER TABLE devices RENAME COLUMN device_code TO serial;
