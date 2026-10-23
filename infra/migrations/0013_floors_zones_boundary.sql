-- 0013: 幾何 schema（PLATFORM-BATCH 卡A）—— floors（§3.2）、zones（§3.3）、sites.boundary（§3.1）
-- ＋assets.home_zone_id／observations.floor_id／position_estimates.floor_id,zone_id 複合租戶 FK。
-- 只做 schema/約束/RLS/授權；不做 domain/HTTP；不改既有 adapter 之 FK 錯誤映射（另案 R-FK-ADAPTER）。
-- 對齊 0007-0011 慣例：installation_id＋tenant_id、UNIQUE(tenant_id,id) 供複合 FK、FORCE RLS、owner app_owner。

-- ── M03 Facilities：floors（樓層）──────────────────────────────
CREATE TABLE floors (
  id                uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id   uuid NOT NULL,
  tenant_id         uuid NOT NULL,
  site_id           uuid NOT NULL,
  code              varchar(32) NOT NULL,
  name              varchar(80) NOT NULL,
  level_number      numeric(6,2) NOT NULL,
  local_origin      geography(Point,4326),
  rotation_deg      numeric(6,2) NOT NULL DEFAULT 0 CHECK (rotation_deg BETWEEN -180 AND 180),
  scale_m_per_unit  numeric(12,6) NOT NULL CHECK (scale_m_per_unit > 0),
  map_asset_url     text,
  status            varchar(16) NOT NULL DEFAULT 'active' CHECK (status IN ('draft','active','inactive')),
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, site_id, id),
  UNIQUE (site_id, code),
  UNIQUE (site_id, level_number),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, site_id) REFERENCES sites (tenant_id, id)
);

-- ── M03 Facilities：zones（區域）──────────────────────────────
CREATE TABLE zones (
  id                uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id   uuid NOT NULL,
  tenant_id         uuid NOT NULL,
  site_id           uuid NOT NULL,
  floor_id          uuid NOT NULL,
  code              varchar(32) NOT NULL,
  name              varchar(80) NOT NULL,
  zone_type         varchar(24) NOT NULL
                      CHECK (zone_type IN ('normal','home','safe','restricted','charging','storage','other')),
  polygon_local     geometry(Polygon,0) NOT NULL
                      CHECK (ST_IsValid(polygon_local) AND NOT ST_IsEmpty(polygon_local)),
  entry_dwell_sec   integer NOT NULL DEFAULT 5 CHECK (entry_dwell_sec BETWEEN 0 AND 300),
  exit_dwell_sec    integer NOT NULL DEFAULT 10 CHECK (exit_dwell_sec BETWEEN 0 AND 300),
  hysteresis_units  numeric(8,2) NOT NULL DEFAULT 3 CHECK (hysteresis_units >= 0),
  priority          smallint NOT NULL DEFAULT 100,
  status            varchar(16) NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive')),
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, site_id, id),
  UNIQUE (tenant_id, site_id, floor_id, id),
  UNIQUE (floor_id, code),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, site_id) REFERENCES sites (tenant_id, id),
  FOREIGN KEY (tenant_id, site_id, floor_id) REFERENCES floors (tenant_id, site_id, id)
);

CREATE INDEX zones_polygon_gist ON zones USING gist (polygon_local);

-- ── M02 sites.boundary（戶外範圍；§3.1）──────────────────────
ALTER TABLE sites ADD COLUMN boundary geography(Polygon,4326);
ALTER TABLE sites ADD CONSTRAINT sites_boundary_valid
  CHECK (boundary IS NULL OR (ST_IsValid(boundary::geometry) AND NOT ST_IsEmpty(boundary::geometry)));
CREATE INDEX sites_boundary_gist ON sites USING gist (boundary);

-- ── 複合租戶 FK 補線（MATCH SIMPLE：可空欄位整條略過）──────────
ALTER TABLE assets ADD CONSTRAINT assets_home_zone_fk
  FOREIGN KEY (tenant_id, site_id, home_zone_id) REFERENCES zones (tenant_id, site_id, id);

ALTER TABLE observations ADD CONSTRAINT observations_floor_fk
  FOREIGN KEY (tenant_id, site_id, floor_id) REFERENCES floors (tenant_id, site_id, id);

ALTER TABLE position_estimates ADD CONSTRAINT position_estimates_floor_fk
  FOREIGN KEY (tenant_id, site_id, floor_id) REFERENCES floors (tenant_id, site_id, id);
ALTER TABLE position_estimates ADD CONSTRAINT position_estimates_zone_fk
  FOREIGN KEY (tenant_id, site_id, floor_id, zone_id) REFERENCES zones (tenant_id, site_id, floor_id, id);
ALTER TABLE position_estimates ADD CONSTRAINT position_estimates_zone_needs_floor
  CHECK (zone_id IS NULL OR floor_id IS NOT NULL);

-- ── RLS（FORCE；floors/zones）＋ owner ────────────────────────
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['floors','zones'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY %1$s_tenant_isolation ON %1$I
      USING (installation_id = app.current_installation() AND tenant_id = app.current_tenant())
      WITH CHECK (installation_id = app.current_installation() AND tenant_id = app.current_tenant())$p$, t);
    EXECUTE format('ALTER TABLE %I OWNER TO app_owner', t);
  END LOOP;
END
$$;

-- ── 授權（表級 SELECT/INSERT/UPDATE；不授 DELETE；status 取代刪除）──
GRANT SELECT, INSERT, UPDATE ON floors, zones TO app_api, app_worker;
