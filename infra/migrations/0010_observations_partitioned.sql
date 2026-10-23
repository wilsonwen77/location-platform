-- PLATFORM-T07A migration 0010：observation_batches（字典 §5.1）＋ observations（§5.2，按 observed_at 月分割）。
-- ingestion domain（T07B）與 /v1/observations:batch HTTP（T07C）另案，本檔只建 schema＋約束＋RLS。
-- 設計鐵則（與 0002/0003/0004 一致）：
--   * 分割表 PK 必含分割鍵（observed_at）；父表與各分割子表都要 ENABLE+FORCE RLS＋owner（否則可繞父表 RLS 直查分割）。
--   * 複合租戶 FK（攜 tenant scope）：跨租戶引用→23503。
--   * observation_batches.id＝冪等識別；unique(device_id,id) 供 observations 複合 FK 目標＋冪等；
--     「同 id 異 payload_sha256→INGEST_IDEMPOTENCY_CONFLICT」之判定屬 application（T07B），schema 僅提供地基。
--   * observations.asset_id 可空（T07B 綁定解析後填）；floor_id 可空、暫無 FK（zones/floors 幾何卡另案）。
--   * 授權：batches 可 UPDATE(ingest_status,reject_summary)；observations 可 UPDATE(asset_id)（綁定解析回填）；
--     其餘欄位不授 UPDATE＝觀測事實不可改（細緻欄位級授權）。

-- ── observation_batches（§5.1；非分割，批次標頭）───────────────
CREATE TABLE observation_batches (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  device_id       uuid NOT NULL,
  received_at     timestamptz NOT NULL DEFAULT now(),
  sent_at         timestamptz NOT NULL,
  sequence_start  bigint NOT NULL CHECK (sequence_start >= 0),
  sequence_end    bigint NOT NULL CHECK (sequence_end >= 0),
  item_count      integer NOT NULL CHECK (item_count BETWEEN 1 AND 100),
  payload_sha256  char(64) NOT NULL,
  ingest_status   varchar(20) NOT NULL DEFAULT 'accepted'
                    CHECK (ingest_status IN ('accepted','partial','rejected','processed')),
  reject_summary  jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (device_id, id),
  CONSTRAINT observation_batches_seq_order CHECK (sequence_end >= sequence_start),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, device_id) REFERENCES devices (tenant_id, id)
);
CREATE INDEX observation_batches_dev ON observation_batches (tenant_id, device_id, received_at DESC);

-- ── observations（§5.2，按 observed_at 月分割）────────────────
CREATE TABLE observations (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  site_id         uuid NOT NULL,
  batch_id        uuid NOT NULL,
  device_id       uuid NOT NULL,
  asset_id        uuid,                      -- 可空；綁定解析後由 T07B 回填
  sequence_no     bigint NOT NULL,
  source_type     varchar(32) NOT NULL
                    CHECK (source_type IN ('gps','ble_associated_gps','ble_rssi','wifi_scan','uwb_range','manual','simulator')),
  observed_at     timestamptz NOT NULL,
  received_at     timestamptz NOT NULL DEFAULT now(),
  latitude        numeric(10,7) CHECK (latitude BETWEEN -90 AND 90),
  longitude       numeric(10,7) CHECK (longitude BETWEEN -180 AND 180),
  altitude_m      numeric(9,2),
  accuracy_m      numeric(9,2) CHECK (accuracy_m >= 0),
  floor_id        uuid,                       -- 可空、暫無 FK（幾何卡 zones/floors 另案）
  local_x         numeric(12,4),
  local_y         numeric(12,4),
  local_z         numeric(12,4),
  rssi_dbm        smallint CHECK (rssi_dbm BETWEEN -127 AND 20),
  anchor_or_ap_id varchar(128),
  companion_tag_seen_at timestamptz,
  motion_state    varchar(16) CHECK (motion_state IN ('unknown','still','walking','vehicle','vibration')),
  battery_pct     numeric(5,2) CHECK (battery_pct BETWEEN 0 AND 100),
  simulated       boolean NOT NULL DEFAULT false,
  raw_payload     jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (observed_at, id),
  UNIQUE (observed_at, device_id, sequence_no),
  CONSTRAINT observations_latlong_paired CHECK ((latitude IS NULL) = (longitude IS NULL)),
  CONSTRAINT observations_companion_required
    CHECK (source_type <> 'ble_associated_gps' OR companion_tag_seen_at IS NOT NULL),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, site_id) REFERENCES sites (tenant_id, id),
  FOREIGN KEY (tenant_id, device_id) REFERENCES devices (tenant_id, id),
  FOREIGN KEY (tenant_id, asset_id) REFERENCES assets (tenant_id, id),
  FOREIGN KEY (device_id, batch_id) REFERENCES observation_batches (device_id, id)
) PARTITION BY RANGE (observed_at);

CREATE INDEX observations_asset_time ON observations (tenant_id, asset_id, observed_at DESC);
CREATE INDEX observations_observed_brin ON observations USING brin (observed_at);

CREATE TABLE observations_2026_10 PARTITION OF observations
  FOR VALUES FROM ('2026-10-01 00:00:00+00') TO ('2026-11-01 00:00:00+00');
CREATE TABLE observations_2026_11 PARTITION OF observations
  FOR VALUES FROM ('2026-11-01 00:00:00+00') TO ('2026-12-01 00:00:00+00');

-- ── RLS（父表＋分割子表皆需）────────────────────────────────
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['observation_batches','observations',
                           'observations_2026_10','observations_2026_11'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY %1$s_tenant_isolation ON %1$I
      USING (installation_id = app.current_installation() AND tenant_id = app.current_tenant())
      WITH CHECK (installation_id = app.current_installation() AND tenant_id = app.current_tenant())$p$, t);
    EXECUTE format('ALTER TABLE %I OWNER TO app_owner', t);
  END LOOP;
END
$$;

-- ── 授權（欄位級；觀測事實不可改，僅開放 asset_id 回填與 batch 狀態轉移）──
GRANT SELECT, INSERT ON observation_batches, observations TO app_api, app_worker;
GRANT UPDATE (ingest_status, reject_summary) ON observation_batches TO app_api, app_worker;
GRANT UPDATE (asset_id) ON observations TO app_api, app_worker;
