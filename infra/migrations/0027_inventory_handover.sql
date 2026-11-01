-- 0027：資產清點與班別交接資料表。
-- 本檔只建立 schema；API 必須在 request_context 內執行，使用 row_version 做樂觀鎖。

CREATE TABLE inventory_sessions (
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL,
  tenant_id uuid NOT NULL,
  site_id uuid NOT NULL,
  code varchar(48) NOT NULL,
  scope_zone_ids uuid[] NOT NULL DEFAULT '{}',
  cutoff_at timestamptz NOT NULL,
  status varchar(16) NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','running','review','completed','cancelled')),
  created_by uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  started_by uuid,
  started_at timestamptz,
  completed_by uuid,
  completed_at timestamptz,
  row_version integer NOT NULL DEFAULT 1 CHECK (row_version > 0),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, site_id, code),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, site_id) REFERENCES sites (tenant_id, id),
  FOREIGN KEY (tenant_id, created_by) REFERENCES principals (tenant_id, id)
);

CREATE TABLE inventory_items (
  installation_id uuid NOT NULL,
  tenant_id uuid NOT NULL,
  session_id uuid NOT NULL,
  asset_id uuid NOT NULL,
  expected_zone_id uuid,
  result varchar(16) NOT NULL DEFAULT 'pending' CHECK (result IN ('pending','present','missing','misplaced','unlocated','exempt')),
  observed_zone_id uuid,
  evidence_position_id uuid,
  reviewed_by uuid,
  reviewed_at timestamptz,
  note text,
  PRIMARY KEY (session_id, asset_id),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, session_id) REFERENCES inventory_sessions (tenant_id, id),
  FOREIGN KEY (tenant_id, asset_id) REFERENCES assets (tenant_id, id),
  FOREIGN KEY (tenant_id, reviewed_by) REFERENCES principals (tenant_id, id)
);

CREATE TABLE handovers (
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL,
  tenant_id uuid NOT NULL,
  site_id uuid NOT NULL,
  code varchar(48) NOT NULL,
  from_user_id uuid NOT NULL,
  to_user_id uuid NOT NULL,
  shift_label varchar(80) NOT NULL,
  inventory_session_id uuid,
  status varchar(16) NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','submitted','accepted','rejected','cancelled')),
  rejection_reason text,
  created_at timestamptz NOT NULL DEFAULT now(),
  submitted_at timestamptz,
  accepted_at timestamptz,
  rejected_at timestamptz,
  row_version integer NOT NULL DEFAULT 1 CHECK (row_version > 0),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, site_id, code),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, site_id) REFERENCES sites (tenant_id, id),
  FOREIGN KEY (tenant_id, from_user_id) REFERENCES principals (tenant_id, id),
  FOREIGN KEY (tenant_id, to_user_id) REFERENCES principals (tenant_id, id),
  FOREIGN KEY (tenant_id, inventory_session_id) REFERENCES inventory_sessions (tenant_id, id),
  CONSTRAINT handovers_different_users CHECK (from_user_id <> to_user_id)
);

CREATE TABLE handover_items (
  installation_id uuid NOT NULL,
  tenant_id uuid NOT NULL,
  handover_id uuid NOT NULL,
  asset_id uuid NOT NULL,
  condition_from varchar(16) NOT NULL CHECK (condition_from IN ('ok','damaged','missing','maintenance','unknown')),
  return_state_snapshot varchar(16) NOT NULL CHECK (return_state_snapshot IN ('unknown','returned','not_returned','overdue','exempt')),
  condition_to varchar(16) CHECK (condition_to IN ('ok','damaged','missing','maintenance','unknown')),
  position_id uuid,
  discrepancy_note text,
  recomputed_return_state varchar(16) CHECK (recomputed_return_state IS NULL OR recomputed_return_state IN ('unknown','returned','not_returned','overdue','exempt')),
  PRIMARY KEY (handover_id, asset_id),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, handover_id) REFERENCES handovers (tenant_id, id),
  FOREIGN KEY (tenant_id, asset_id) REFERENCES assets (tenant_id, id)
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['inventory_sessions','inventory_items','handovers','handover_items'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY %1$s_tenant_isolation ON %1$I
      USING (installation_id = app.current_installation() AND tenant_id = app.current_tenant())
      WITH CHECK (installation_id = app.current_installation() AND tenant_id = app.current_tenant())$p$, t);
    EXECUTE format('ALTER TABLE %I OWNER TO app_owner', t);
  END LOOP;
END
$$;

GRANT SELECT, INSERT, UPDATE ON inventory_sessions, inventory_items, handovers, handover_items TO app_api;
GRANT SELECT ON inventory_sessions, inventory_items, handovers, handover_items TO app_worker;
