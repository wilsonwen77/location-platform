-- PLATFORM-T03 R2 migration 0005：安全事件群（05 §5-§10）。
-- 全租戶表複合 FK＋FORCE RLS；evidence/sos/escalation/calibration append-only。

-- ── 規則 profile（05 §5；R3 四眼：created_by != approved_by 由 app/測試保證）──
CREATE TABLE safety_rule_profiles (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  profile_code    varchar(64) NOT NULL,
  version         integer NOT NULL CHECK (version >= 1),
  scope_type      varchar(16) NOT NULL CHECK (scope_type IN ('platform','tenant','site','asset_type','device_model')),
  scope_id        varchar(128),
  status          varchar(16) NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','review','active','retired')),
  rules           jsonb NOT NULL,
  content_hash    char(64) NOT NULL,
  created_by      uuid,
  approved_by     uuid,
  effective_from  timestamptz,
  effective_to    timestamptz,
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, profile_code, version),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id)
);

-- ── 安全事件（05 §6；狀態可轉移 → 可 UPDATE）──────────────
CREATE TABLE safety_events (
  id                  uuid NOT NULL DEFAULT uuidv7(),
  installation_id     uuid NOT NULL,
  tenant_id           uuid NOT NULL,
  device_id           uuid NOT NULL,
  asset_id            uuid,
  event_type          varchar(32) NOT NULL CHECK (event_type IN ('sos','fall_suspected','immobility_suspected','temperature_high','temperature_low','tamper_suspected','battery_low','battery_critical','sensor_degraded','device_offline','binding_separation_suspected')),
  trigger_source      varchar(24) NOT NULL CHECK (trigger_source IN ('app_button','hardware_button','auto_rule','caregiver','api_integration','simulator')),
  severity            varchar(8) NOT NULL CHECK (severity IN ('info','warning','high','critical')),
  status              varchar(16) NOT NULL DEFAULT 'open' CHECK (status IN ('open','acknowledged','in_progress','resolved','cancelled')),
  dedupe_key          varchar(192) NOT NULL,
  first_detected_at   timestamptz NOT NULL,
  last_detected_at    timestamptz NOT NULL,
  server_received_at  timestamptz NOT NULL DEFAULT now(),
  position_snapshot_id uuid,                       -- 定位快照屬 T08，本輪不建 FK
  rule_profile_id     uuid,
  rule_version        varchar(32) NOT NULL,
  engineering_score   numeric(5,2) CHECK (engineering_score IS NULL OR (engineering_score >= 0 AND engineering_score <= 100)),
  evidence_summary    jsonb NOT NULL DEFAULT '{}'::jsonb,
  acknowledged_by     uuid,
  acknowledged_at     timestamptz,
  resolution_code     varchar(64),
  resolution_note     text,
  cancel_source       varchar(64),
  cancel_reason       text,
  aggregate_version   bigint NOT NULL DEFAULT 1 CHECK (aggregate_version >= 1),
  created_at          timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, device_id) REFERENCES devices (tenant_id, id),
  FOREIGN KEY (tenant_id, asset_id) REFERENCES assets (tenant_id, id),
  FOREIGN KEY (tenant_id, rule_profile_id) REFERENCES safety_rule_profiles (tenant_id, id)
);
-- 同 tenant、event_type、dedupe_key 只有一個未結案（05 §6）
CREATE UNIQUE INDEX safety_events_open_dedupe
  ON safety_events (tenant_id, event_type, dedupe_key)
  WHERE status IN ('open','acknowledged','in_progress');

-- ── 事件證據（05 §7；append-only）──────────────────────────
CREATE TABLE safety_event_evidence (
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  event_id        uuid NOT NULL,
  evidence_type   varchar(16) NOT NULL CHECK (evidence_type IN ('reading','position','binding','device_state','user_input')),
  evidence_id     uuid NOT NULL,
  role            varchar(16) NOT NULL CHECK (role IN ('trigger','supporting','contradicting')),
  captured_at     timestamptz NOT NULL DEFAULT now(),
  summary_hash    char(64) NOT NULL,
  PRIMARY KEY (event_id, evidence_type, evidence_id),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, event_id) REFERENCES safety_events (tenant_id, id)
);

-- ── SOS 傳輸（05 §8；append-only）──────────────────────────
CREATE TABLE sos_transmissions (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  safety_event_id uuid NOT NULL,
  device_id       uuid NOT NULL,
  client_event_id uuid NOT NULL,
  attempt_no      integer NOT NULL CHECK (attempt_no >= 1),
  transport       varchar(16) NOT NULL CHECK (transport IN ('wifi','cellular','ble_gateway','websocket','http','offline_queue')),
  state           varchar(16) NOT NULL CHECK (state IN ('queued','transmitting','server_received','failed')),
  payload_hash    char(64) NOT NULL,
  attempted_at    timestamptz NOT NULL DEFAULT now(),
  acknowledged_at timestamptz,
  error_code      varchar(64),
  next_retry_at   timestamptz,
  PRIMARY KEY (id),
  UNIQUE (tenant_id, device_id, client_event_id, attempt_no),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, device_id) REFERENCES devices (tenant_id, id),
  FOREIGN KEY (tenant_id, safety_event_id) REFERENCES safety_events (tenant_id, id)
);

-- ── 升級步驟（05 §9；重試狀態表，attempted_at/result/next_retry_at 可更新，非 append-only）──
CREATE TABLE safety_escalation_steps (
  id                   uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id      uuid NOT NULL,
  tenant_id            uuid NOT NULL,
  safety_event_id      uuid NOT NULL,
  step_no              integer NOT NULL CHECK (step_no >= 1),
  target_type          varchar(32) NOT NULL,
  target_ref           varchar(128) NOT NULL,
  channel              varchar(32) NOT NULL,
  scheduled_at         timestamptz,
  attempted_at         timestamptz,
  result               varchar(32),
  provider_message_ref varchar(128),
  error_code           varchar(64),
  next_retry_at        timestamptz,
  PRIMARY KEY (id),
  UNIQUE (safety_event_id, step_no, channel, target_ref),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, safety_event_id) REFERENCES safety_events (tenant_id, id)
);

-- ── 感測器校正（05 §10）────────────────────────────────────
CREATE TABLE sensor_calibrations (
  id                 uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id    uuid NOT NULL,
  tenant_id          uuid NOT NULL,
  device_id          uuid NOT NULL,
  capability_code    varchar(64) NOT NULL,
  calibration_type   varchar(32) NOT NULL,
  reference_value    numeric,
  calibration_offset numeric,
  calibration_scale  numeric,
  unit_code          varchar(24),
  performed_at       timestamptz NOT NULL DEFAULT now(),
  expires_at         timestamptz,
  performed_by       uuid,
  certificate_ref    varchar(128),
  result             varchar(32),
  content_hash       char(64) NOT NULL,
  PRIMARY KEY (id),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, device_id) REFERENCES devices (tenant_id, id)
);

-- ── RLS ────────────────────────────────────────────────────
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['safety_rule_profiles','safety_events','safety_event_evidence','sos_transmissions','safety_escalation_steps','sensor_calibrations'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY %1$s_tenant_isolation ON %1$I
      USING (installation_id = app.current_installation() AND tenant_id = app.current_tenant())
      WITH CHECK (installation_id = app.current_installation() AND tenant_id = app.current_tenant())$p$, t);
  END LOOP;
END
$$;

ALTER TABLE safety_rule_profiles   OWNER TO app_owner;
ALTER TABLE safety_events          OWNER TO app_owner;
ALTER TABLE safety_event_evidence  OWNER TO app_owner;
ALTER TABLE sos_transmissions      OWNER TO app_owner;
ALTER TABLE safety_escalation_steps OWNER TO app_owner;
ALTER TABLE sensor_calibrations    OWNER TO app_owner;

-- events/profiles 可轉狀態 → 允許 UPDATE。
-- evidence 與 sos_transmissions 為 append-only（05 §7/§8「歷次傳輸不可刪」；更正用補償紀錄）→ 只 SELECT/INSERT＋trigger 強制。
-- safety_escalation_steps 是「重試狀態」表（attempted_at/result/next_retry_at 會更新），非 append-only → 允許 UPDATE。
GRANT SELECT, INSERT, UPDATE ON safety_rule_profiles, safety_events TO app_api;
GRANT SELECT, INSERT, UPDATE ON safety_events TO app_worker;
GRANT SELECT ON safety_rule_profiles TO app_worker;
GRANT SELECT, INSERT ON safety_event_evidence, sos_transmissions, safety_escalation_steps, sensor_calibrations TO app_api, app_worker;
GRANT UPDATE ON safety_escalation_steps TO app_worker;

-- append-only 強制：evidence 與 sos_transmissions 禁 UPDATE/DELETE，連 owner 也擋（Codex R1 Major）。
CREATE TRIGGER safety_event_evidence_append_only
  BEFORE UPDATE OR DELETE ON safety_event_evidence
  FOR EACH ROW EXECUTE FUNCTION app.forbid_mutation();
CREATE TRIGGER sos_transmissions_append_only
  BEFORE UPDATE OR DELETE ON sos_transmissions
  FOR EACH ROW EXECUTE FUNCTION app.forbid_mutation();
