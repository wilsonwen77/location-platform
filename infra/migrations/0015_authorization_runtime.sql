-- PLATFORM-FAST-FACTORY-BUILDINGS-CRUD：最小可執行 RBAC 權限核心。
-- 本檔只提供 API 執行時判斷；角色版本、預設角色組合與後台管理畫面屬後續專案。

CREATE TABLE permission_capabilities (
  code          varchar(128) PRIMARY KEY,
  description   varchar(300) NOT NULL,
  status        varchar(16) NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive')),
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE tenant_roles (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  code            varchar(64) NOT NULL,
  name            varchar(120) NOT NULL,
  status          varchar(16) NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive')),
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, code),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id)
);

CREATE TABLE role_capability_grants (
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  role_id         uuid NOT NULL,
  capability_code varchar(128) NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, role_id, capability_code),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, role_id) REFERENCES tenant_roles (tenant_id, id),
  FOREIGN KEY (capability_code) REFERENCES permission_capabilities (code)
);

CREATE TABLE role_assignments (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  principal_id    uuid NOT NULL,
  role_id         uuid NOT NULL,
  site_id         uuid,
  status          varchar(16) NOT NULL DEFAULT 'active' CHECK (status IN ('active','revoked')),
  valid_from      timestamptz NOT NULL DEFAULT now(),
  valid_until     timestamptz,
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, principal_id) REFERENCES principals (tenant_id, id),
  FOREIGN KEY (tenant_id, role_id) REFERENCES tenant_roles (tenant_id, id),
  FOREIGN KEY (tenant_id, site_id) REFERENCES sites (tenant_id, id),
  CHECK (valid_until IS NULL OR valid_until > valid_from)
);

CREATE INDEX role_assignments_lookup_idx
  ON role_assignments (tenant_id, principal_id, status, site_id);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['tenant_roles','role_capability_grants','role_assignments'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY %1$s_tenant_isolation ON %1$I
      USING (installation_id = app.current_installation() AND tenant_id = app.current_tenant())
      WITH CHECK (installation_id = app.current_installation() AND tenant_id = app.current_tenant())$p$, t);
  END LOOP;
END
$$;

ALTER TABLE permission_capabilities OWNER TO app_owner;
ALTER TABLE tenant_roles OWNER TO app_owner;
ALTER TABLE role_capability_grants OWNER TO app_owner;
ALTER TABLE role_assignments OWNER TO app_owner;

GRANT SELECT ON permission_capabilities, tenant_roles, role_capability_grants, role_assignments
  TO app_api, app_worker;

INSERT INTO permission_capabilities (code, description) VALUES
  ('facilities.building.read', '查看情境允許站點內的大樓'),
  ('facilities.building.manage', '新增、修改或停用情境允許站點內的大樓')
ON CONFLICT (code) DO NOTHING;
