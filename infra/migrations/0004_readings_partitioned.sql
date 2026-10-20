-- PLATFORM-T03 R2 migration 0004：上報/去重/狀態/健康（含月份分區）。
-- 分區表 PK 必含 partition key（05 §2、§11、§12.3）。
-- 複合租戶 FK (tenant_id, device_id) → devices(tenant_id, id)。

-- ── sensor_readings（按 sampled_at 月分區）──────────────────
CREATE TABLE sensor_readings (
  id              uuid NOT NULL DEFAULT uuidv7(),
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  device_id       uuid NOT NULL,
  asset_id        uuid,
  event_id        uuid NOT NULL,
  capability_code varchar(64) NOT NULL,
  reading_type    varchar(16) NOT NULL CHECK (reading_type IN ('scalar','vector3','state','batch_feature')),
  value_numeric   numeric,
  value_vector    jsonb,
  value_state     varchar(64),
  unit_code       varchar(24) NOT NULL,
  sequence_no     bigint NOT NULL CHECK (sequence_no >= 0),
  sampled_at      timestamptz NOT NULL,
  received_at     timestamptz NOT NULL DEFAULT now(),
  time_quality    varchar(16) NOT NULL CHECK (time_quality IN ('trusted','untrusted','reset_detected')),
  data_quality    varchar(16) NOT NULL CHECK (data_quality IN ('good','degraded','out_of_range','suspected_fault')),
  source_version  varchar(64) NOT NULL,
  metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (sampled_at, id),
  UNIQUE (sampled_at, device_id, event_id),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, device_id) REFERENCES devices (tenant_id, id),
  FOREIGN KEY (tenant_id, asset_id) REFERENCES assets (tenant_id, id)
) PARTITION BY RANGE (sampled_at);

CREATE INDEX sensor_readings_dev_time ON sensor_readings (tenant_id, device_id, sampled_at DESC);
CREATE INDEX sensor_readings_asset_time ON sensor_readings (tenant_id, asset_id, sampled_at DESC);

-- 兩個月份分區（驗收用兩月 fixture、pruning、detach/retention）
CREATE TABLE sensor_readings_2026_10 PARTITION OF sensor_readings
  FOR VALUES FROM ('2026-10-01 00:00:00+00') TO ('2026-11-01 00:00:00+00');
CREATE TABLE sensor_readings_2026_11 PARTITION OF sensor_readings
  FOR VALUES FROM ('2026-11-01 00:00:00+00') TO ('2026-12-01 00:00:00+00');

-- ── 跨分區全域去重鍵（05 §3）─────────────────────────────
CREATE TABLE ingestion_idempotency_keys (
  installation_id   uuid NOT NULL,
  tenant_id         uuid NOT NULL,
  device_id         uuid NOT NULL,
  event_id          uuid NOT NULL,
  payload_hash      char(64) NOT NULL,
  first_received_at timestamptz NOT NULL DEFAULT now(),
  result_code       varchar(64) NOT NULL,
  expires_at        timestamptz NOT NULL,
  PRIMARY KEY (device_id, event_id),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, device_id) REFERENCES devices (tenant_id, id)
);

-- ── 裝置狀態轉移（append-only，05 §4）──────────────────────
CREATE TABLE device_state_transitions (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  device_id       uuid NOT NULL,
  from_state      varchar(16) CHECK (from_state IN ('active','idle','light_sleep','deep_sleep','offline','shutdown','shipping','unknown')),
  to_state        varchar(16) NOT NULL CHECK (to_state IN ('active','idle','light_sleep','deep_sleep','offline','shutdown','shipping','unknown')),
  reason_code     varchar(64) NOT NULL,
  wake_source     varchar(16) CHECK (wake_source IN ('button','motion','timer','charger','network','sos','unknown')),
  entered_at      timestamptz NOT NULL DEFAULT now(),
  expected_report_at timestamptz,
  observed_by     varchar(16) NOT NULL CHECK (observed_by IN ('device','server','admin','simulator')),
  rule_version    varchar(32) NOT NULL,
  PRIMARY KEY (id),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, device_id) REFERENCES devices (tenant_id, id)
);

-- ── 裝置健康快照（按 observed_at 月分區，05 §11）────────────
CREATE TABLE device_health_snapshots (
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  device_id       uuid NOT NULL,
  observed_at     timestamptz NOT NULL,
  battery_percent numeric(5,2),
  battery_voltage numeric(6,3),
  charging_state  varchar(16),
  storage_free_bytes bigint,
  queue_depth     integer,
  clock_offset_ms integer,
  sensor_status   jsonb NOT NULL DEFAULT '{}'::jsonb,
  firmware_version varchar(64),
  connectivity    jsonb NOT NULL DEFAULT '{}'::jsonb,
  health_state    varchar(16),
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (device_id, observed_at),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, device_id) REFERENCES devices (tenant_id, id)
) PARTITION BY RANGE (observed_at);

CREATE TABLE device_health_snapshots_2026_10 PARTITION OF device_health_snapshots
  FOR VALUES FROM ('2026-10-01 00:00:00+00') TO ('2026-11-01 00:00:00+00');
CREATE TABLE device_health_snapshots_2026_11 PARTITION OF device_health_snapshots
  FOR VALUES FROM ('2026-11-01 00:00:00+00') TO ('2026-12-01 00:00:00+00');

-- ── RLS（分區表的 policy 定義在父表，對分區生效）──────────────
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['sensor_readings','ingestion_idempotency_keys','device_state_transitions','device_health_snapshots'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY %1$s_tenant_isolation ON %1$I
      USING (installation_id = app.current_installation() AND tenant_id = app.current_tenant())
      WITH CHECK (installation_id = app.current_installation() AND tenant_id = app.current_tenant())$p$, t);
  END LOOP;
END
$$;

-- 分區子表也需 RLS：GRANT 會下傳到分區，非 owner 可直接查分區，必須同樣受限（否則繞過父表 RLS）。
DO $$
DECLARE p text;
BEGIN
  FOREACH p IN ARRAY ARRAY['sensor_readings_2026_10','sensor_readings_2026_11','device_health_snapshots_2026_10','device_health_snapshots_2026_11'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', p);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', p);
    EXECUTE format($q$CREATE POLICY %1$s_tenant_isolation ON %1$I
      USING (installation_id = app.current_installation() AND tenant_id = app.current_tenant())
      WITH CHECK (installation_id = app.current_installation() AND tenant_id = app.current_tenant())$q$, p);
    EXECUTE format('ALTER TABLE %I OWNER TO app_owner', p);
  END LOOP;
END
$$;

ALTER TABLE sensor_readings          OWNER TO app_owner;
ALTER TABLE ingestion_idempotency_keys OWNER TO app_owner;
ALTER TABLE device_state_transitions OWNER TO app_owner;
ALTER TABLE device_health_snapshots  OWNER TO app_owner;

-- 原始 reading / transition / health append-only（05 §12.5）：只給 SELECT/INSERT，不給 UPDATE/DELETE。
GRANT SELECT, INSERT ON sensor_readings, ingestion_idempotency_keys, device_state_transitions, device_health_snapshots TO app_api, app_worker;
-- 去重鍵非 append-only（result/expiry 可更新），允許 worker UPDATE。
GRANT UPDATE ON ingestion_idempotency_keys TO app_worker;

-- append-only 強制（05 §12.5）：reading/health/transition 禁 UPDATE/DELETE，連 owner 也擋。
-- 分區父表上的 row trigger 於 PostgreSQL 13+ 會套用到各分區子表。
CREATE TRIGGER sensor_readings_append_only
  BEFORE UPDATE OR DELETE ON sensor_readings
  FOR EACH ROW EXECUTE FUNCTION app.forbid_mutation();
CREATE TRIGGER device_health_snapshots_append_only
  BEFORE UPDATE OR DELETE ON device_health_snapshots
  FOR EACH ROW EXECUTE FUNCTION app.forbid_mutation();
CREATE TRIGGER device_state_transitions_append_only
  BEFORE UPDATE OR DELETE ON device_state_transitions
  FOR EACH ROW EXECUTE FUNCTION app.forbid_mutation();
