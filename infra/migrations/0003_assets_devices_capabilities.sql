-- PLATFORM-T03 R2 migration 0003：資產、裝置、裝置能力。
-- 複合租戶 FK 的核心示範：device_capabilities(tenant_id, device_id) → devices(tenant_id, id)。
-- tenant A 的能力列指向 tenant B 的裝置 → 複合 FK 找不到 → SQLSTATE 23503。

CREATE TABLE assets (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  asset_type      varchar(32) NOT NULL CHECK (asset_type IN ('person','object','vehicle','equipment')),
  code            varchar(64) NOT NULL,
  display_name    varchar(200),
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, code),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id)
);

CREATE TABLE devices (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  serial          varchar(128) NOT NULL,
  model           varchar(128),
  asset_id        uuid,
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, serial),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, asset_id) REFERENCES assets (tenant_id, id)
);

CREATE TABLE device_capabilities (
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  device_id       uuid NOT NULL,
  capability_code varchar(64) NOT NULL,
  status          varchar(16) NOT NULL DEFAULT 'unknown'
                    CHECK (status IN ('reported','verified','disabled','unknown')),
  source          varchar(16) NOT NULL
                    CHECK (source IN ('manufacturer','provisioning','device_report','admin')),
  schema_version  integer NOT NULL DEFAULT 1 CHECK (schema_version >= 1),
  constraints     jsonb NOT NULL DEFAULT '{}'::jsonb,
  verified_at     timestamptz,
  verified_by     uuid,
  valid_from      timestamptz NOT NULL DEFAULT now(),
  valid_to        timestamptz,
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (device_id, capability_code),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, device_id) REFERENCES devices (tenant_id, id)
);

-- 同能力最多一筆「目前有效且 verified」（05 §1）
CREATE UNIQUE INDEX device_capabilities_one_active_verified
  ON device_capabilities (tenant_id, device_id, capability_code)
  WHERE valid_to IS NULL AND status = 'verified';
CREATE INDEX device_capabilities_lookup ON device_capabilities (tenant_id, device_id, status);

-- ── RLS ────────────────────────────────────────────────────
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['assets','devices','device_capabilities'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY %1$s_tenant_isolation ON %1$I
      USING (installation_id = app.current_installation() AND tenant_id = app.current_tenant())
      WITH CHECK (installation_id = app.current_installation() AND tenant_id = app.current_tenant())$p$, t);
  END LOOP;
END
$$;

ALTER TABLE assets              OWNER TO app_owner;
ALTER TABLE devices             OWNER TO app_owner;
ALTER TABLE device_capabilities OWNER TO app_owner;

GRANT SELECT, INSERT, UPDATE ON assets, devices, device_capabilities TO app_api;
GRANT SELECT ON assets, devices, device_capabilities TO app_worker;
