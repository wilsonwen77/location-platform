-- PLATFORM-SAFETY-TRANSITIONS：安全事件人工處理歷史、冪等與人工分類 capability。

INSERT INTO permission_capabilities (code, description) VALUES
  ('safety.event.confirm', '以具資格的人員身分確認安全事件分類')
ON CONFLICT (code) DO UPDATE SET description = EXCLUDED.description;

CREATE TABLE safety_event_transitions (
  id                uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id   uuid NOT NULL,
  tenant_id         uuid NOT NULL,
  event_id          uuid NOT NULL,
  from_status       varchar(24) NOT NULL CHECK (from_status IN ('open','acknowledged','in_progress','resolved','cancelled')),
  to_status         varchar(24) NOT NULL CHECK (to_status IN ('open','acknowledged','in_progress','resolved','cancelled')),
  action_code       varchar(32) NOT NULL CHECK (action_code IN ('acknowledge','start_response','confirm','resolve')),
  actor_type        varchar(16) NOT NULL CHECK (actor_type IN ('user','integration')),
  actor_id          uuid NOT NULL,
  occurred_at       timestamptz NOT NULL DEFAULT now(),
  reason_code       varchar(64) NOT NULL,
  note              text NOT NULL,
  classification    varchar(32) CHECK (classification IS NULL OR classification IN ('human_confirmed','false_alarm','unable_to_confirm')),
  idempotency_key   varchar(128) NOT NULL,
  request_hash      char(64) NOT NULL,
  aggregate_version bigint NOT NULL CHECK (aggregate_version >= 2),
  response_snapshot jsonb NOT NULL,
  PRIMARY KEY (id),
  UNIQUE (tenant_id, event_id, idempotency_key),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, event_id) REFERENCES safety_events (tenant_id, id),
  FOREIGN KEY (tenant_id, actor_id) REFERENCES principals (tenant_id, id),
  CHECK ((action_code = 'confirm') = (classification IS NOT NULL))
);

ALTER TABLE safety_event_transitions ENABLE ROW LEVEL SECURITY;
ALTER TABLE safety_event_transitions FORCE ROW LEVEL SECURITY;
CREATE POLICY safety_event_transitions_tenant_isolation ON safety_event_transitions
  USING (installation_id = app.current_installation() AND tenant_id = app.current_tenant())
  WITH CHECK (installation_id = app.current_installation() AND tenant_id = app.current_tenant());

ALTER TABLE safety_event_transitions OWNER TO app_owner;
GRANT SELECT, INSERT ON safety_event_transitions TO app_api, app_worker;

CREATE TRIGGER safety_event_transitions_append_only
  BEFORE UPDATE OR DELETE ON safety_event_transitions
  FOR EACH ROW EXECUTE FUNCTION app.forbid_mutation();

