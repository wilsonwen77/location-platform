-- PLATFORM-T03 R2 migration 0002：租戶骨架與身分/情境骨架。
-- 共同欄位：installation_id、tenant_id、created_at；租戶表一律 ENABLE＋FORCE RLS。
-- 子表以複合租戶 FK（攜 tenant scope）避免合法 UUID 指向別租戶（05 §12.2）。

-- ── 租戶三層 ───────────────────────────────────────────────
CREATE TABLE installations (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code        varchar(64) NOT NULL UNIQUE,
  display_name varchar(200) NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE tenants (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL REFERENCES installations(id),
  code            varchar(64) NOT NULL,
  display_name    varchar(200) NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (installation_id, id),            -- 複合 FK 目標
  UNIQUE (installation_id, code)
);

CREATE TABLE sites (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  code            varchar(64) NOT NULL,
  display_name    varchar(200) NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),                  -- 複合 FK 目標
  UNIQUE (tenant_id, code),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id)
);

-- ── 身分 / 情境骨架（auth 邏輯屬 T04，本輪只建表與隔離）────────
CREATE TABLE principals (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  subject         varchar(255) NOT NULL,      -- IdP sub（T04 填寫語意）
  display_name    varchar(200),
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, subject),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id)
);

CREATE TABLE sessions (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  principal_id    uuid NOT NULL,
  issued_at       timestamptz NOT NULL DEFAULT now(),
  expires_at      timestamptz NOT NULL,
  revoked_at      timestamptz,
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, principal_id) REFERENCES principals (tenant_id, id)
);

CREATE TABLE active_contexts (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  principal_id    uuid NOT NULL,
  site_id         uuid,
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, principal_id) REFERENCES principals (tenant_id, id),
  FOREIGN KEY (tenant_id, site_id) REFERENCES sites (tenant_id, id)
);

-- ── RLS ────────────────────────────────────────────────────
-- installations 以自身 id 當 installation scope；tenants 加 tenant scope；其餘租戶表 installation＋tenant 雙範圍。
ALTER TABLE installations ENABLE ROW LEVEL SECURITY;
ALTER TABLE installations FORCE ROW LEVEL SECURITY;
CREATE POLICY installations_scope ON installations
  USING (id = app.current_installation())
  WITH CHECK (id = app.current_installation());

ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;
ALTER TABLE tenants FORCE ROW LEVEL SECURITY;
CREATE POLICY tenants_scope ON tenants
  USING (installation_id = app.current_installation() AND id = app.current_tenant())
  WITH CHECK (installation_id = app.current_installation() AND id = app.current_tenant());

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['sites','principals','sessions','active_contexts'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY %1$s_tenant_isolation ON %1$I
      USING (installation_id = app.current_installation() AND tenant_id = app.current_tenant())
      WITH CHECK (installation_id = app.current_installation() AND tenant_id = app.current_tenant())$p$, t);
  END LOOP;
END
$$;

-- ── 擁有權與授權 ────────────────────────────────────────────
ALTER TABLE installations   OWNER TO app_owner;
ALTER TABLE tenants         OWNER TO app_owner;
ALTER TABLE sites           OWNER TO app_owner;
ALTER TABLE principals      OWNER TO app_owner;
ALTER TABLE sessions        OWNER TO app_owner;
ALTER TABLE active_contexts OWNER TO app_owner;

-- api 可讀寫租戶內資料；installations/tenants 為供裝資料，執行期只讀。
GRANT SELECT ON installations, tenants TO app_api, app_worker;
GRANT SELECT, INSERT, UPDATE ON sites, principals, sessions, active_contexts TO app_api;
GRANT SELECT ON sites, principals, sessions, active_contexts TO app_worker;
