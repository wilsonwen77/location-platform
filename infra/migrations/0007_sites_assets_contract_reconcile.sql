-- PLATFORM-T05A migration 0007：sites/assets 對齊 T02 凍結契約（Base_Site／Base_Asset）與資料字典 02（§3.1/§4.1 欄位＋長度；幾何/FK 依 Wilson 方案 C 另案，見下）。
-- Wilson 2026-10-17 核可「方案 A」：解開 T03「禁 0007+」鎖，只新增此檔；只碰 sites、assets 兩表。
-- R3（Wilson 2026-10-17 定案「方案 C」）：依 Codex R1 Major#2 收斂資料字典長度缺口，但幾何/FK 另案——
--   sites：code varchar(64→32)、name(200→120)；assets：name(200→120)、asset_type varchar(32→24)。空表收斂無資料風險。
--   sites.boundary geography(Polygon,4326)+GiST 與 assets.home_zone_id→zones FK（字典 §3.1/§4.1）併入未來 floors/zones 幾何卡，本輪不做。
-- 不動 RLS、不動 UNIQUE(tenant_id,id)（sites/assets 皆為別表複合 FK 目標 assets_tenant_id_id_key / sites_tenant_id_id_key）。
-- 約束名已於套 0001-0006 的真庫以 pg_constraint 實測確認（assets_asset_type_check、assets_tenant_id_code_key），非憑猜。
-- 本環境無既有資料（每次拋棄式容器乾淨套用）；backfill 與「先可空再設 NOT NULL」為帶資料環境的防禦寫法，乾淨庫為 no-op。

-- ── sites（現有 id, installation_id, tenant_id, code, display_name, created_at）──
ALTER TABLE sites RENAME COLUMN display_name TO name;          -- 原 NOT NULL，保留
ALTER TABLE sites ALTER COLUMN code TYPE varchar(32);          -- 字典 §3.1：code varchar(32)（原 64；空表安全收斂）
ALTER TABLE sites ALTER COLUMN name TYPE varchar(120);         -- 字典 §3.1：name varchar(120)（原 display_name 200）
ALTER TABLE sites ADD COLUMN site_type varchar(24) NOT NULL DEFAULT 'other'
  CHECK (site_type IN ('factory','hospital','office','park','high_tech','other'));
ALTER TABLE sites ADD COLUMN timezone varchar(64) NOT NULL DEFAULT 'Asia/Taipei';
ALTER TABLE sites ADD COLUMN status varchar(16) NOT NULL DEFAULT 'active'
  CHECK (status IN ('draft','active','inactive'));
ALTER TABLE sites ADD COLUMN updated_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE sites ADD COLUMN row_version integer NOT NULL DEFAULT 1 CHECK (row_version > 0);
-- 註：sites.boundary geography(Polygon,4326)+GiST 字典 §3.1 要求，Wilson 2026-10-17 定案「方案 C」併入未來 floors/zones 幾何卡，本輪不做。

-- ── assets（現有 id, installation_id, tenant_id, asset_type, code, display_name, created_at）──
ALTER TABLE assets RENAME COLUMN code TO asset_code;
ALTER TABLE assets RENAME COLUMN display_name TO name;
UPDATE assets SET name = asset_code WHERE name IS NULL;        -- backfill 後才能設 NOT NULL
ALTER TABLE assets ALTER COLUMN name SET NOT NULL;
ALTER TABLE assets ALTER COLUMN name TYPE varchar(120);        -- 字典 §4.1：name varchar(120)（原 display_name 200）
ALTER TABLE assets ADD COLUMN site_id uuid;                    -- 先可空（本環境無既有資料）
ALTER TABLE assets ALTER COLUMN site_id SET NOT NULL;
ALTER TABLE assets ADD FOREIGN KEY (tenant_id, site_id) REFERENCES sites (tenant_id, id);
ALTER TABLE assets ALTER COLUMN asset_type TYPE varchar(24);   -- 字典 §4.1：asset_type varchar(24)（原 32）
ALTER TABLE assets DROP CONSTRAINT assets_asset_type_check;    -- 實測確認名
ALTER TABLE assets ADD CONSTRAINT assets_asset_type_check
  CHECK (asset_type IN ('person','equipment','tool','vehicle','product','other'));
ALTER TABLE assets ADD COLUMN home_zone_id uuid;               -- 可空，暫不建 FK（zones 表未存在）
ALTER TABLE assets ADD COLUMN criticality varchar(16) NOT NULL DEFAULT 'normal'
  CHECK (criticality IN ('low','normal','high','critical'));
ALTER TABLE assets ADD COLUMN metadata jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE assets ADD COLUMN status varchar(16) NOT NULL DEFAULT 'active'
  CHECK (status IN ('active','inactive','lost','maintenance'));
ALTER TABLE assets ADD COLUMN updated_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE assets ADD COLUMN deleted_at timestamptz;
ALTER TABLE assets ADD COLUMN row_version integer NOT NULL DEFAULT 1 CHECK (row_version > 0);
ALTER TABLE assets DROP CONSTRAINT assets_tenant_id_code_key; -- rename 後仍是此名；實測確認
CREATE UNIQUE INDEX assets_tenant_asset_code_active
  ON assets (tenant_id, asset_code) WHERE deleted_at IS NULL;
CREATE INDEX idx_assets_site_status ON assets (tenant_id, site_id, status);

-- ── 回滾（rollback，不屬自動套用；帶資料環境執行前須評估）───────────────────
-- ALTER TABLE sites ALTER COLUMN name TYPE varchar(200);
-- ALTER TABLE sites ALTER COLUMN code TYPE varchar(64);
-- ALTER TABLE assets ALTER COLUMN asset_type TYPE varchar(32);
-- ALTER TABLE assets ALTER COLUMN name TYPE varchar(200);
-- DROP INDEX IF EXISTS idx_assets_site_status;
-- DROP INDEX IF EXISTS assets_tenant_asset_code_active;
-- ALTER TABLE assets ADD CONSTRAINT assets_tenant_id_code_key UNIQUE (tenant_id, asset_code);
-- ALTER TABLE assets DROP CONSTRAINT assets_asset_type_check;
-- ALTER TABLE assets ADD CONSTRAINT assets_asset_type_check
--   CHECK (asset_type IN ('person','object','vehicle','equipment'));
-- ALTER TABLE assets DROP COLUMN row_version, DROP COLUMN deleted_at, DROP COLUMN updated_at,
--   DROP COLUMN status, DROP COLUMN metadata, DROP COLUMN criticality, DROP COLUMN home_zone_id;
-- ALTER TABLE assets DROP CONSTRAINT assets_tenant_id_site_id_fkey;  -- FK 自動命名
-- ALTER TABLE assets DROP COLUMN site_id;
-- ALTER TABLE assets ALTER COLUMN name DROP NOT NULL;
-- ALTER TABLE assets RENAME COLUMN name TO display_name;
-- ALTER TABLE assets RENAME COLUMN asset_code TO code;
-- ALTER TABLE sites DROP COLUMN row_version, DROP COLUMN updated_at, DROP COLUMN status,
--   DROP COLUMN timezone, DROP COLUMN site_type;
-- ALTER TABLE sites RENAME COLUMN name TO display_name;
