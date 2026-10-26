-- PLATFORM-SAFETY-HARDENING：跨租戶事件 ID 隔離＋SOS 人員/裝置授權。

-- client_event_id 目前沿用 safety_events.id。將 PK 收斂到 tenant scope，保留既有事件 ID/receipt 相容性，
-- 同時讓不同租戶可安全使用相同 client_event_id。既有 UNIQUE(tenant_id,id) 保留給複合 FK 使用。
ALTER TABLE safety_events DROP CONSTRAINT safety_events_pkey;
ALTER TABLE safety_events ADD CONSTRAINT safety_events_pkey PRIMARY KEY (tenant_id, id);

-- 所有只靠 event UUID 的子表唯一鍵一併 tenant-scope 化，避免後續 evidence/escalation 再出現跨租戶碰撞。
ALTER TABLE safety_event_evidence DROP CONSTRAINT safety_event_evidence_pkey;
ALTER TABLE safety_event_evidence
  ADD CONSTRAINT safety_event_evidence_pkey PRIMARY KEY (tenant_id, event_id, evidence_type, evidence_id);

DO $block$
DECLARE unique_name text;
BEGIN
  SELECT c.conname INTO unique_name
  FROM pg_constraint c
  WHERE c.conrelid = 'safety_escalation_steps'::regclass
    AND c.contype = 'u'
    AND pg_get_constraintdef(c.oid) = 'UNIQUE (safety_event_id, step_no, channel, target_ref)';
  IF unique_name IS NULL THEN
    RAISE EXCEPTION '找不到 safety_escalation_steps 舊唯一鍵';
  END IF;
  EXECUTE format('ALTER TABLE safety_escalation_steps DROP CONSTRAINT %I', unique_name);
END
$block$;
ALTER TABLE safety_escalation_steps
  ADD CONSTRAINT safety_escalation_steps_tenant_event_step_uq
  UNIQUE (tenant_id, safety_event_id, step_no, channel, target_ref);

INSERT INTO permission_capabilities (code, description) VALUES
  ('safety.sos.trigger_self', '為明確授權給自己的裝置發起 SOS')
ON CONFLICT (code) DO UPDATE SET description = EXCLUDED.description;

-- 角色範本是不可變版本：建立 v2，不回頭改 v1 的含義。
INSERT INTO role_template_versions (code, version, name, plain_description, limitations, status)
SELECT code, 2, name, plain_description, limitations, status
FROM role_template_versions WHERE version = 1
ON CONFLICT (code, version) DO NOTHING;

INSERT INTO role_template_capabilities (template_code, template_version, capability_code)
SELECT template_code, 2, capability_code
FROM role_template_capabilities WHERE template_version = 1
ON CONFLICT DO NOTHING;
INSERT INTO role_template_capabilities (template_code, template_version, capability_code)
SELECT code, 2, 'safety.sos.trigger_self'
FROM (VALUES ('tenant_admin'),('site_manager'),('shift_lead'),('operator')) AS roles(code)
ON CONFLICT DO NOTHING;

-- 受控升級 bootstrap：只替四個既有標準角色 code 補 capability；不碰自訂角色與外部／唯讀角色。
-- 後續新角色走 v2 範本與既有四眼核准流程；不得放寬「不可轉授自己沒有的能力」。
INSERT INTO role_capability_grants (installation_id, tenant_id, role_id, capability_code)
SELECT r.installation_id, r.tenant_id, r.id, 'safety.sos.trigger_self'
FROM tenant_roles r
WHERE r.status = 'active' AND r.code IN ('tenant_admin','site_manager','shift_lead','operator')
ON CONFLICT DO NOTHING;

-- 只代表「此人可用此裝置發 SOS」，不推測資產所有權、佩戴者或一般裝置管理權。
CREATE TABLE sos_principal_device_grants (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  principal_id    uuid NOT NULL,
  device_id       uuid NOT NULL,
  status          varchar(16) NOT NULL DEFAULT 'active' CHECK (status IN ('active','revoked')),
  valid_from      timestamptz NOT NULL DEFAULT now(),
  valid_until     timestamptz,
  created_by      uuid NOT NULL,
  reason          varchar(500) NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, principal_id) REFERENCES principals (tenant_id, id),
  FOREIGN KEY (tenant_id, device_id) REFERENCES devices (tenant_id, id),
  FOREIGN KEY (tenant_id, created_by) REFERENCES principals (tenant_id, id),
  CHECK (valid_until IS NULL OR valid_until > valid_from)
);

CREATE UNIQUE INDEX sos_principal_device_grants_one_active
  ON sos_principal_device_grants (tenant_id, principal_id, device_id)
  WHERE status = 'active' AND valid_until IS NULL;
CREATE INDEX sos_principal_device_grants_lookup
  ON sos_principal_device_grants (tenant_id, principal_id, device_id, status);

ALTER TABLE sos_principal_device_grants ENABLE ROW LEVEL SECURITY;
ALTER TABLE sos_principal_device_grants FORCE ROW LEVEL SECURITY;
CREATE POLICY sos_principal_device_grants_tenant_site_isolation ON sos_principal_device_grants
  USING (
    installation_id = app.current_installation() AND tenant_id = app.current_tenant()
    AND EXISTS (SELECT 1 FROM devices d WHERE d.tenant_id = sos_principal_device_grants.tenant_id
      AND d.id = sos_principal_device_grants.device_id
      AND (app.current_site_ids() IS NULL OR d.site_id = ANY(app.current_site_ids())))
  )
  WITH CHECK (
    installation_id = app.current_installation() AND tenant_id = app.current_tenant()
    AND EXISTS (SELECT 1 FROM devices d WHERE d.tenant_id = sos_principal_device_grants.tenant_id
      AND d.id = sos_principal_device_grants.device_id
      AND (app.current_site_ids() IS NULL OR d.site_id = ANY(app.current_site_ids())))
  );

ALTER TABLE sos_principal_device_grants OWNER TO app_owner;
GRANT SELECT ON sos_principal_device_grants TO app_api, app_worker;
GRANT INSERT, UPDATE ON sos_principal_device_grants TO app_api;
