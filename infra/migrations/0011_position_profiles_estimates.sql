-- PLATFORM-T08A migration 0011：position_profiles（字典 §5.3）＋ position_estimates（§5.4，按 estimated_at 月分割）。
-- 定位演算法（T08B）與 /v1/positions/latest HTTP（T08C）另案，本檔只建 schema＋約束＋RLS。
-- 設計鐵則（與 0004/0010 一致）：
--   * 分割表 PK 必含分割鍵（estimated_at）；父表與各分割子表都要 ENABLE+FORCE RLS＋owner app_owner。
--   * 複合租戶 FK（攜 tenant scope）：跨租戶引用→23503。
--   * position_estimates.is_latest 每 asset 單一＝字典 §5.4『unique(asset_id) where is_latest』。PostgreSQL
--     分割表的唯一索引必須含分割鍵，無法在父表做「不含 estimated_at」之部分唯一索引；故於【各分割子表】
--     建部分唯一索引（同月內每 asset 單一 is_latest）＝DB 兜底；跨月之全域單一最新由應用層單一交易（翻舊=false、
--     設新=true，字典 §5.4『更新最新值需單一交易』）＋每 asset 鎖/序列化（避免併發兩筆同時 setlatest）保證＝
--     屬 T08B/T08C，此處以殘留揭露（R-ISLATEST-CROSS-PARTITION）。
--   * zone_id/floor_id 可空、暫無 FK（zones/floors 幾何卡另案，比照 observations）。
--   * 授權：profiles 可 UPDATE(status,effective_until,approved_by)（狀態轉移）；estimates 可 UPDATE(is_latest)
--     （最新值切換）；其餘估算事實不可改＝欄位級授權。

-- ── position_profiles（§5.3；非分割，定位設定檔）──────────────
CREATE TABLE position_profiles (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  site_id         uuid NOT NULL,
  name            varchar(80) NOT NULL,
  version         integer NOT NULL CHECK (version >= 1),
  status          varchar(16) NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft','active','retired')),
  parameters      jsonb NOT NULL DEFAULT '{}'::jsonb,
  effective_from  timestamptz,
  effective_until timestamptz,
  approved_by     uuid,
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),                       -- 供 position_estimates 複合 FK (tenant,profile) 目標
  UNIQUE (site_id, version),                    -- §5.3：每 site 版本唯一
  CONSTRAINT position_profiles_window CHECK (effective_until IS NULL OR effective_from IS NULL OR effective_until > effective_from),
  CONSTRAINT position_profiles_active_approved CHECK (status <> 'active' OR approved_by IS NOT NULL),  -- active 時 approved_by NN
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, site_id) REFERENCES sites (tenant_id, id)
);
-- §5.3：每 site 只能一個 active。
CREATE UNIQUE INDEX position_profiles_one_active ON position_profiles (site_id) WHERE status = 'active';

-- ── position_estimates（§5.4，按 estimated_at 月分割）─────────
CREATE TABLE position_estimates (
  id                    uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id       uuid NOT NULL,
  tenant_id             uuid NOT NULL,
  site_id               uuid NOT NULL,
  asset_id              uuid NOT NULL,
  estimated_at          timestamptz NOT NULL,
  source_type           varchar(32) NOT NULL
                          CHECK (source_type IN ('gps','ble_associated_gps','ble_rssi','wifi_scan','uwb_range','manual','simulator')),
  source_observation_ids uuid[] NOT NULL CHECK (cardinality(source_observation_ids) >= 1),  -- cardinality 空陣列回 0（array_length 回 NULL 會誤放行）
  profile_id            uuid NOT NULL,
  profile_version       integer NOT NULL,
  latitude              numeric(10,7) CHECK (latitude BETWEEN -90 AND 90),
  longitude             numeric(10,7) CHECK (longitude BETWEEN -180 AND 180),
  accuracy_m            numeric(9,2) CHECK (accuracy_m >= 0),
  floor_id              uuid,                   -- 可空、暫無 FK（幾何卡另案）
  local_x               numeric(12,4),
  local_y               numeric(12,4),
  local_z               numeric(12,4),
  zone_id               uuid,                   -- 可空、暫無 FK（幾何卡另案）
  quality_score         numeric(5,2) NOT NULL CHECK (quality_score BETWEEN 0 AND 100),
  quality_band          varchar(12) NOT NULL
                          CHECK (quality_band IN ('excellent','good','fair','poor','stale')),
  explanation           jsonb NOT NULL DEFAULT '{}'::jsonb,
  simulated             boolean NOT NULL DEFAULT false,   -- 契約 PositionEstimate.simulated（＋/v1/positions/latest include_simulated 過濾）
  is_latest             boolean NOT NULL DEFAULT false,
  created_at            timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (estimated_at, id),
  CONSTRAINT position_estimates_latlong_paired CHECK ((latitude IS NULL) = (longitude IS NULL)),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, site_id) REFERENCES sites (tenant_id, id),
  FOREIGN KEY (tenant_id, asset_id) REFERENCES assets (tenant_id, id),
  FOREIGN KEY (tenant_id, profile_id) REFERENCES position_profiles (tenant_id, id)
) PARTITION BY RANGE (estimated_at);

CREATE INDEX idx_estimates_asset_time ON position_estimates (tenant_id, asset_id, estimated_at DESC);
-- GiST 點位（§5.4）：以 (longitude,latitude) 之 point 建索引（核心 gist point_ops；室內 NULL 不入索）。
CREATE INDEX position_estimates_gist ON position_estimates USING gist (point(longitude::float8, latitude::float8));

CREATE TABLE position_estimates_2026_10 PARTITION OF position_estimates
  FOR VALUES FROM ('2026-10-01 00:00:00+00') TO ('2026-11-01 00:00:00+00');
CREATE TABLE position_estimates_2026_11 PARTITION OF position_estimates
  FOR VALUES FROM ('2026-11-01 00:00:00+00') TO ('2026-12-01 00:00:00+00');

-- §5.4：每 asset 單一 is_latest。分割表唯一索引須含分割鍵，無法於父表做不含 estimated_at 之部分唯一；
-- 故於各分割子表建部分唯一索引（同月內每 asset 單一 is_latest＝DB 兜底）；跨月全域單一最新由應用層
-- 單一交易＋每 asset 鎖/序列化保證（T08B/T08C；見 R-ISLATEST-CROSS-PARTITION 殘留）。
CREATE UNIQUE INDEX position_estimates_2026_10_one_latest ON position_estimates_2026_10 (asset_id) WHERE is_latest;
CREATE UNIQUE INDEX position_estimates_2026_11_one_latest ON position_estimates_2026_11 (asset_id) WHERE is_latest;

-- ── RLS（父表＋分割子表皆需）────────────────────────────────
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['position_profiles','position_estimates',
                           'position_estimates_2026_10','position_estimates_2026_11'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY %1$s_tenant_isolation ON %1$I
      USING (installation_id = app.current_installation() AND tenant_id = app.current_tenant())
      WITH CHECK (installation_id = app.current_installation() AND tenant_id = app.current_tenant())$p$, t);
    EXECUTE format('ALTER TABLE %I OWNER TO app_owner', t);
  END LOOP;
END
$$;

-- ── 授權（欄位級；估算事實不可改，僅開放狀態轉移與最新值切換）──
GRANT SELECT, INSERT ON position_profiles, position_estimates TO app_api, app_worker;
GRANT UPDATE (status, effective_until, approved_by) ON position_profiles TO app_api, app_worker;
GRANT UPDATE (is_latest) ON position_estimates TO app_api, app_worker;
