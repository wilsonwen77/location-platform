-- PLATFORM-AUTHORIZATION-CATALOG-SLICE1：六套角色範本、不可變修訂與四眼核准。

CREATE TABLE role_template_versions (
  code              varchar(64) NOT NULL,
  version           integer NOT NULL CHECK (version >= 1),
  name              varchar(120) NOT NULL,
  plain_description varchar(500) NOT NULL,
  limitations       jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(limitations) = 'array'),
  status            varchar(16) NOT NULL DEFAULT 'active' CHECK (status IN ('active','retired')),
  created_at        timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (code, version)
);

CREATE TABLE role_template_capabilities (
  template_code    varchar(64) NOT NULL,
  template_version integer NOT NULL,
  capability_code varchar(128) NOT NULL,
  PRIMARY KEY (template_code, template_version, capability_code),
  FOREIGN KEY (template_code, template_version)
    REFERENCES role_template_versions (code, version),
  FOREIGN KEY (capability_code) REFERENCES permission_capabilities (code)
);

CREATE TABLE tenant_role_revisions (
  id               uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id  uuid NOT NULL,
  tenant_id        uuid NOT NULL,
  role_code        varchar(64) NOT NULL,
  template_code    varchar(64),
  template_version integer,
  reason           varchar(500) NOT NULL,
  scope            jsonb NOT NULL,
  status           varchar(32) NOT NULL DEFAULT 'DRAFT' CHECK (status IN (
                     'DRAFT','IMPACT_PREVIEW','PENDING_APPROVAL','APPROVED','ACTIVE',
                     'RETIRED','VALIDATION_FAILED','REJECTED','ACTIVATION_FAILED')),
  content_hash     char(64) NOT NULL,
  idempotency_key  varchar(128) NOT NULL,
  request_hash     char(64) NOT NULL,
  row_version      integer NOT NULL DEFAULT 1 CHECK (row_version >= 1),
  proposed_by      uuid NOT NULL,
  approved_by      uuid,
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, proposed_by) REFERENCES principals (tenant_id, id),
  FOREIGN KEY (tenant_id, approved_by) REFERENCES principals (tenant_id, id),
  FOREIGN KEY (template_code, template_version)
    REFERENCES role_template_versions (code, version),
  CHECK (jsonb_typeof(scope) = 'object'),
  CHECK (approved_by IS NULL OR proposed_by <> approved_by)
);

CREATE TABLE tenant_role_revision_capabilities (
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  revision_id     uuid NOT NULL,
  capability_code varchar(128) NOT NULL,
  PRIMARY KEY (tenant_id, revision_id, capability_code),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, revision_id) REFERENCES tenant_role_revisions (tenant_id, id),
  FOREIGN KEY (capability_code) REFERENCES permission_capabilities (code)
);

CREATE TABLE tenant_role_revision_approvals (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  revision_id     uuid NOT NULL,
  content_hash    char(64) NOT NULL,
  approver_id     uuid NOT NULL,
  reason          varchar(500) NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, revision_id, approver_id, content_hash),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, revision_id) REFERENCES tenant_role_revisions (tenant_id, id),
  FOREIGN KEY (tenant_id, approver_id) REFERENCES principals (tenant_id, id)
);

CREATE OR REPLACE FUNCTION app.enforce_role_approval_separation() RETURNS trigger
  LANGUAGE plpgsql AS $fn$
DECLARE proposer uuid;
BEGIN
  SELECT proposed_by INTO proposer FROM tenant_role_revisions
    WHERE tenant_id = NEW.tenant_id AND id = NEW.revision_id;
  IF proposer IS NULL THEN
    RAISE EXCEPTION '角色版本不存在' USING ERRCODE = '23503';
  END IF;
  IF proposer = NEW.approver_id THEN
    RAISE EXCEPTION '提出者不可核准自己的角色升權' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$fn$;
ALTER FUNCTION app.enforce_role_approval_separation() OWNER TO app_owner;
CREATE TRIGGER tenant_role_revision_approvals_four_eyes
  BEFORE INSERT ON tenant_role_revision_approvals
  FOR EACH ROW EXECUTE FUNCTION app.enforce_role_approval_separation();

CREATE UNIQUE INDEX role_assignments_one_active_scope
  ON role_assignments (tenant_id, principal_id, role_id, COALESCE(site_id, '00000000-0000-0000-0000-000000000000'::uuid))
  WHERE status = 'active';

ALTER TABLE role_assignments
  ADD COLUMN idempotency_key varchar(128),
  ADD COLUMN request_hash char(64),
  ADD COLUMN created_by uuid,
  ADD COLUMN reason varchar(500),
  ADD FOREIGN KEY (tenant_id, created_by) REFERENCES principals (tenant_id, id);
CREATE UNIQUE INDEX role_assignments_idempotency
  ON role_assignments (tenant_id, idempotency_key) WHERE idempotency_key IS NOT NULL;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'tenant_role_revisions','tenant_role_revision_capabilities','tenant_role_revision_approvals'
  ] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY %1$s_tenant_isolation ON %1$I
      USING (installation_id = app.current_installation() AND tenant_id = app.current_tenant())
      WITH CHECK (installation_id = app.current_installation() AND tenant_id = app.current_tenant())$p$, t);
  END LOOP;
END
$$;

ALTER TABLE role_template_versions OWNER TO app_owner;
ALTER TABLE role_template_capabilities OWNER TO app_owner;
ALTER TABLE tenant_role_revisions OWNER TO app_owner;
ALTER TABLE tenant_role_revision_capabilities OWNER TO app_owner;
ALTER TABLE tenant_role_revision_approvals OWNER TO app_owner;

GRANT SELECT ON role_template_versions, role_template_capabilities TO app_api, app_worker;
GRANT SELECT, INSERT, UPDATE ON tenant_role_revisions TO app_api;
GRANT SELECT, INSERT ON tenant_role_revision_capabilities, tenant_role_revision_approvals TO app_api;
GRANT SELECT, INSERT, UPDATE ON tenant_roles, role_assignments TO app_api;
GRANT SELECT, INSERT, DELETE ON role_capability_grants TO app_api;

INSERT INTO permission_capabilities (code, description) VALUES
  ('authorization.role.read', '查看角色範本、角色版本與影響預覽'),
  ('authorization.role.manage', '建立或調整授權範圍內的角色草稿'),
  ('authorization.role.approve', '以不同真人核准升權角色版本'),
  ('authorization.role.activate', '啟用已完成預覽與必要核准的角色版本'),
  ('authorization.role.assign', '指派或撤銷授權範圍內的角色'),
  ('assets.asset.read', '查看授權範圍內的資產'),
  ('assets.asset.manage', '管理授權範圍內的資產'),
  ('safety.event.read', '查看授權範圍內的安全事件'),
  ('safety.event.acknowledge', '確認已收到授權範圍內的安全事件'),
  ('safety.event.start_response', '開始處理授權範圍內的安全事件'),
  ('safety.event.resolve', '結案授權範圍內的安全事件'),
  ('inventory.session.manage', '建立與管理清點工作'),
  ('inventory.session.execute', '執行被指派的清點工作'),
  ('inventory.discrepancy.review', '覆核清點差異'),
  ('handover.record.manage', '管理交接與差異覆核'),
  ('handover.record.execute', '執行被指派的交接'),
  ('configuration.setting.read', '查看有效設定與版本'),
  ('configuration.setting.propose', '提出授權範圍內的設定修訂'),
  ('audit.event.read', '查看授權範圍內的稽核紀錄'),
  ('quota.usage.read', '查看方案使用量與額度狀態')
ON CONFLICT (code) DO UPDATE SET description = EXCLUDED.description;

INSERT INTO role_template_versions (code, version, name, plain_description, limitations) VALUES
  ('tenant_admin', 1, '客戶總管理員', '管理自己客戶的帳號、角色、場域與一般營運功能。', '["不能改中央值","不能提高自己的額度","不能自行授予臨床資格","R3 不可跳過第二人覆核"]'),
  ('site_manager', 1, '場域管理員', '管理被授權站點內的人員、資產、設備與場域設定。', '["只限指定站點","不得授予客戶總管理員","不得跨租戶"]'),
  ('shift_lead', 1, '班別主管', '負責當班警報、清點、交接、差異覆核與工作分派。', '["不管理帳號","不修改核心設定","不做需要專業資格的最終確認"]'),
  ('operator', 1, '現場操作員', '執行被指派的查找、掃碼、綁定、清點、交接與警報處理。', '["只處理被指派範圍","不做高風險最終覆核","不管理角色"]'),
  ('auditor_viewer', 1, '稽核／唯讀人員', '在核准範圍內查看資料、報表、設定版本與稽核紀錄。', '["不能修改資料","匯出仍需理由、遮罩與數量限制"]'),
  ('restricted_external', 1, '受限外部人員', '承包商、協作者或家屬的起始範本；預設沒有資料能力。', '["預設拒絕","必須另有指定對象、目的、範圍與期限的 AccessGrant"]')
ON CONFLICT (code, version) DO NOTHING;

INSERT INTO role_template_capabilities (template_code, template_version, capability_code)
SELECT x.template_code, 1, x.capability_code
FROM (VALUES
  ('tenant_admin','authorization.role.read'),('tenant_admin','authorization.role.manage'),
  ('tenant_admin','authorization.role.approve'),('tenant_admin','authorization.role.activate'),
  ('tenant_admin','authorization.role.assign'),('tenant_admin','facilities.building.read'),
  ('tenant_admin','facilities.building.manage'),('tenant_admin','assets.asset.read'),
  ('tenant_admin','assets.asset.manage'),('tenant_admin','safety.event.read'),
  ('tenant_admin','safety.event.acknowledge'),('tenant_admin','safety.event.start_response'),
  ('tenant_admin','safety.event.resolve'),('tenant_admin','inventory.session.manage'),
  ('tenant_admin','handover.record.manage'),('tenant_admin','configuration.setting.read'),
  ('tenant_admin','configuration.setting.propose'),('tenant_admin','audit.event.read'),
  ('tenant_admin','quota.usage.read'),
  ('site_manager','authorization.role.read'),('site_manager','authorization.role.manage'),
  ('site_manager','authorization.role.assign'),('site_manager','facilities.building.read'),
  ('site_manager','facilities.building.manage'),('site_manager','assets.asset.read'),
  ('site_manager','assets.asset.manage'),('site_manager','safety.event.read'),
  ('site_manager','safety.event.acknowledge'),('site_manager','safety.event.start_response'),
  ('site_manager','safety.event.resolve'),('site_manager','inventory.session.manage'),
  ('site_manager','handover.record.manage'),('site_manager','configuration.setting.read'),
  ('site_manager','configuration.setting.propose'),('site_manager','audit.event.read'),
  ('shift_lead','facilities.building.read'),('shift_lead','assets.asset.read'),
  ('shift_lead','safety.event.read'),('shift_lead','safety.event.acknowledge'),
  ('shift_lead','safety.event.start_response'),('shift_lead','safety.event.resolve'),
  ('shift_lead','inventory.session.manage'),('shift_lead','inventory.discrepancy.review'),
  ('shift_lead','handover.record.manage'),
  ('operator','facilities.building.read'),('operator','assets.asset.read'),
  ('operator','safety.event.read'),('operator','safety.event.acknowledge'),
  ('operator','safety.event.start_response'),('operator','inventory.session.execute'),
  ('operator','handover.record.execute'),
  ('auditor_viewer','authorization.role.read'),('auditor_viewer','facilities.building.read'),
  ('auditor_viewer','assets.asset.read'),('auditor_viewer','safety.event.read'),
  ('auditor_viewer','configuration.setting.read'),('auditor_viewer','audit.event.read'),
  ('auditor_viewer','quota.usage.read')
) AS x(template_code, capability_code)
ON CONFLICT DO NOTHING;
