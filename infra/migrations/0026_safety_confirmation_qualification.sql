-- 0026：Safety 人工確認資格＋資料庫防繞。
-- capability（角色能不能操作）與 qualification（此人是否具有效資格）是兩道不同門檻。
-- resolve 仍為 Wilson 明定紅線；HTTP、adapter 與 DB 三層都拒絕進入不可逆終態。

CREATE TABLE safety_confirmation_qualifications (
  id                 uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id    uuid NOT NULL,
  tenant_id          uuid NOT NULL,
  principal_id       uuid NOT NULL,
  site_id            uuid NOT NULL,
  qualification_code varchar(64) NOT NULL
    CHECK (qualification_code = 'safety_event_confirmation'),
  status             varchar(16) NOT NULL DEFAULT 'active'
    CHECK (status IN ('active','revoked')),
  valid_from         timestamptz NOT NULL DEFAULT now(),
  valid_until        timestamptz,
  approved_by        uuid NOT NULL,
  reason             varchar(500) NOT NULL CHECK (length(btrim(reason)) > 0),
  created_at         timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, principal_id) REFERENCES principals (tenant_id, id),
  FOREIGN KEY (tenant_id, site_id) REFERENCES sites (tenant_id, id),
  FOREIGN KEY (tenant_id, approved_by) REFERENCES principals (tenant_id, id),
  CHECK (valid_until IS NULL OR valid_until > valid_from)
);

CREATE UNIQUE INDEX safety_confirmation_qualifications_one_open
  ON safety_confirmation_qualifications (tenant_id, principal_id, site_id, qualification_code)
  WHERE status = 'active' AND valid_until IS NULL;
CREATE INDEX safety_confirmation_qualifications_lookup
  ON safety_confirmation_qualifications
  (tenant_id, principal_id, site_id, qualification_code, status, valid_from, valid_until);

ALTER TABLE safety_confirmation_qualifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE safety_confirmation_qualifications FORCE ROW LEVEL SECURITY;
CREATE POLICY safety_confirmation_qualifications_scope
  ON safety_confirmation_qualifications
  USING (
    installation_id = app.current_installation()
    AND tenant_id = app.current_tenant()
    AND (app.current_site_ids() IS NULL OR site_id = ANY(app.current_site_ids()))
  )
  WITH CHECK (
    installation_id = app.current_installation()
    AND tenant_id = app.current_tenant()
    AND (app.current_site_ids() IS NULL OR site_id = ANY(app.current_site_ids()))
  );

ALTER TABLE safety_confirmation_qualifications OWNER TO app_owner;
GRANT SELECT ON safety_confirmation_qualifications TO app_api, app_worker;

CREATE OR REPLACE FUNCTION app.safety_actor_has_capability(p_capability text, p_site_id uuid)
RETURNS boolean LANGUAGE sql STABLE AS $fn$
  SELECT app.current_user_id() IS NOT NULL AND EXISTS (
    SELECT 1
    FROM role_assignments ra
    JOIN tenant_roles tr ON tr.tenant_id = ra.tenant_id AND tr.id = ra.role_id
    JOIN role_capability_grants rcg ON rcg.tenant_id = tr.tenant_id AND rcg.role_id = tr.id
    JOIN permission_capabilities pc ON pc.code = rcg.capability_code
    WHERE ra.tenant_id = app.current_tenant()
      AND ra.principal_id = app.current_user_id()
      AND rcg.capability_code = p_capability
      AND ra.status = 'active' AND tr.status = 'active' AND pc.status = 'active'
      AND ra.valid_from <= CURRENT_TIMESTAMP
      AND (ra.valid_until IS NULL OR ra.valid_until > CURRENT_TIMESTAMP)
      AND (ra.site_id IS NULL OR ra.site_id = p_site_id)
  )
$fn$;
ALTER FUNCTION app.safety_actor_has_capability(text, uuid) OWNER TO app_owner;
REVOKE ALL ON FUNCTION app.safety_actor_has_capability(text, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.safety_actor_has_capability(text, uuid) TO app_api;

CREATE OR REPLACE FUNCTION app.safety_actor_is_qualified(p_site_id uuid)
RETURNS boolean LANGUAGE sql STABLE AS $fn$
  SELECT app.current_user_id() IS NOT NULL AND EXISTS (
    SELECT 1 FROM safety_confirmation_qualifications q
    WHERE q.tenant_id = app.current_tenant()
      AND q.principal_id = app.current_user_id()
      AND q.site_id = p_site_id
      AND q.qualification_code = 'safety_event_confirmation'
      AND q.status = 'active'
      AND q.valid_from <= CURRENT_TIMESTAMP
      AND (q.valid_until IS NULL OR q.valid_until > CURRENT_TIMESTAMP)
  )
$fn$;
ALTER FUNCTION app.safety_actor_is_qualified(uuid) OWNER TO app_owner;
REVOKE ALL ON FUNCTION app.safety_actor_is_qualified(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.safety_actor_is_qualified(uuid) TO app_api;

CREATE OR REPLACE FUNCTION app.enforce_safety_event_insert() RETURNS trigger
LANGUAGE plpgsql AS $fn$
BEGIN
  -- 先讓原本的 CHECK 處理非法列舉／小於 1，保留穩定 SQLSTATE 23514。
  IF NEW.status NOT IN ('open','acknowledged','in_progress','resolved','cancelled')
     OR NEW.aggregate_version < 1 THEN
    RETURN NEW;
  END IF;
  IF NEW.status <> 'open' OR NEW.aggregate_version <> 1
     OR NEW.acknowledged_by IS NOT NULL OR NEW.acknowledged_at IS NOT NULL
     OR NEW.resolution_code IS NOT NULL OR NEW.resolution_note IS NOT NULL
     OR NEW.cancel_source IS NOT NULL OR NEW.cancel_reason IS NOT NULL THEN
    RAISE EXCEPTION '新安全事件只能以 open、version 1 建立；不得直接插入人工處理後狀態'
      USING ERRCODE = '45010';
  END IF;
  RETURN NEW;
END
$fn$;
ALTER FUNCTION app.enforce_safety_event_insert() OWNER TO app_owner;
REVOKE ALL ON FUNCTION app.enforce_safety_event_insert() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.enforce_safety_event_insert() TO app_api;
CREATE TRIGGER safety_events_open_only_insert
  BEFORE INSERT ON safety_events
  FOR EACH ROW EXECUTE FUNCTION app.enforce_safety_event_insert();

CREATE OR REPLACE FUNCTION app.enforce_safety_event_update() RETURNS trigger
LANGUAGE plpgsql AS $fn$
DECLARE
  event_site uuid;
  required_capability text;
BEGIN
  IF NEW.status IS NOT DISTINCT FROM OLD.status
     AND NEW.aggregate_version IS NOT DISTINCT FROM OLD.aggregate_version THEN
    RETURN NEW;
  END IF;

  IF app.current_user_id() IS NULL THEN
    RAISE EXCEPTION '安全事件人工處理缺少已驗證 user 情境' USING ERRCODE = '45010';
  END IF;
  SELECT d.site_id INTO event_site
    FROM devices d WHERE d.tenant_id = OLD.tenant_id AND d.id = OLD.device_id;
  IF event_site IS NULL
     OR (app.current_site_ids() IS NOT NULL AND NOT event_site = ANY(app.current_site_ids())) THEN
    RAISE EXCEPTION '安全事件不在目前 site 情境' USING ERRCODE = '45010';
  END IF;
  IF NEW.aggregate_version <> OLD.aggregate_version + 1 THEN
    RAISE EXCEPTION '安全事件版本必須逐次加一' USING ERRCODE = '45010';
  END IF;

  IF OLD.status = 'open' AND NEW.status = 'acknowledged' THEN
    required_capability := 'safety.event.acknowledge';
    IF NEW.acknowledged_by IS DISTINCT FROM app.current_user_id()
       OR NEW.acknowledged_at IS NULL THEN
      RAISE EXCEPTION 'acknowledge 必須留下目前真人與時間' USING ERRCODE = '45010';
    END IF;
  ELSIF OLD.status = 'acknowledged' AND NEW.status = 'in_progress' THEN
    required_capability := 'safety.event.start_response';
  ELSIF OLD.status = NEW.status AND OLD.status IN ('acknowledged','in_progress') THEN
    required_capability := 'safety.event.confirm';
    IF NOT app.safety_actor_is_qualified(event_site) THEN
      RAISE EXCEPTION '人工分類除了 capability 之外還需要有效資格' USING ERRCODE = '45011';
    END IF;
  ELSE
    RAISE EXCEPTION '不允許的安全事件狀態轉移（% → %）；resolve/cancelled 尚未開放',
      OLD.status, NEW.status USING ERRCODE = '45010';
  END IF;

  IF NOT app.safety_actor_has_capability(required_capability, event_site) THEN
    RAISE EXCEPTION '缺少安全事件處理 capability：%', required_capability USING ERRCODE = '45010';
  END IF;
  RETURN NEW;
END
$fn$;
ALTER FUNCTION app.enforce_safety_event_update() OWNER TO app_owner;
REVOKE ALL ON FUNCTION app.enforce_safety_event_update() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.enforce_safety_event_update() TO app_api;
CREATE TRIGGER safety_events_guarded_transition
  BEFORE UPDATE ON safety_events
  FOR EACH ROW EXECUTE FUNCTION app.enforce_safety_event_update();

ALTER TABLE safety_event_transitions
  ADD CONSTRAINT safety_event_transitions_one_version
  UNIQUE (tenant_id, event_id, aggregate_version);

CREATE OR REPLACE FUNCTION app.validate_safety_transition_insert() RETURNS trigger
LANGUAGE plpgsql AS $fn$
DECLARE
  event_status text;
  event_version bigint;
  event_site uuid;
  required_capability text;
BEGIN
  IF app.current_user_id() IS NULL OR NEW.actor_id IS DISTINCT FROM app.current_user_id() THEN
    RAISE EXCEPTION 'transition actor 必須是目前已驗證真人' USING ERRCODE = '45010';
  END IF;
  SELECT e.status, e.aggregate_version, d.site_id
    INTO event_status, event_version, event_site
    FROM safety_events e
    JOIN devices d ON d.tenant_id = e.tenant_id AND d.id = e.device_id
    WHERE e.tenant_id = NEW.tenant_id AND e.id = NEW.event_id;
  IF event_status IS NULL
     OR (app.current_site_ids() IS NOT NULL AND NOT event_site = ANY(app.current_site_ids())) THEN
    RAISE EXCEPTION 'transition 對應事件不存在或不在目前 site 情境' USING ERRCODE = '45010';
  END IF;
  IF NEW.aggregate_version <> event_version OR NEW.to_status <> event_status THEN
    RAISE EXCEPTION 'transition 版本／目標狀態與事件不一致' USING ERRCODE = '45012';
  END IF;

  IF NEW.action_code = 'acknowledge'
     AND NEW.from_status = 'open' AND NEW.to_status = 'acknowledged' THEN
    required_capability := 'safety.event.acknowledge';
  ELSIF NEW.action_code = 'start_response'
     AND NEW.from_status = 'acknowledged' AND NEW.to_status = 'in_progress' THEN
    required_capability := 'safety.event.start_response';
  ELSIF NEW.action_code = 'confirm'
     AND NEW.from_status = NEW.to_status AND NEW.to_status IN ('acknowledged','in_progress') THEN
    required_capability := 'safety.event.confirm';
    IF NOT app.safety_actor_is_qualified(event_site) THEN
      RAISE EXCEPTION '人工分類缺少有效資格' USING ERRCODE = '45011';
    END IF;
  ELSE
    RAISE EXCEPTION 'transition action/from/to 組合不合法或 resolve 尚未開放'
      USING ERRCODE = '45012';
  END IF;

  IF NOT app.safety_actor_has_capability(required_capability, event_site) THEN
    RAISE EXCEPTION 'transition actor 缺少 capability：%', required_capability USING ERRCODE = '45010';
  END IF;
  IF NEW.response_snapshot->>'status' IS DISTINCT FROM NEW.to_status
     OR COALESCE(NEW.response_snapshot->>'aggregate_version','') <> NEW.aggregate_version::text THEN
    RAISE EXCEPTION 'transition response_snapshot 與事件結果不一致' USING ERRCODE = '45012';
  END IF;
  RETURN NEW;
END
$fn$;
ALTER FUNCTION app.validate_safety_transition_insert() OWNER TO app_owner;
REVOKE ALL ON FUNCTION app.validate_safety_transition_insert() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.validate_safety_transition_insert() TO app_api;
CREATE TRIGGER safety_event_transitions_validate
  BEFORE INSERT ON safety_event_transitions
  FOR EACH ROW EXECUTE FUNCTION app.validate_safety_transition_insert();

CREATE OR REPLACE FUNCTION app.require_safety_transition_history() RETURNS trigger
LANGUAGE plpgsql AS $fn$
DECLARE n integer;
BEGIN
  IF NEW.status IS NOT DISTINCT FROM OLD.status
     AND NEW.aggregate_version IS NOT DISTINCT FROM OLD.aggregate_version THEN
    RETURN NULL;
  END IF;
  SELECT count(*) INTO n FROM safety_event_transitions t
    WHERE t.tenant_id = NEW.tenant_id AND t.event_id = NEW.id
      AND t.aggregate_version = NEW.aggregate_version
      AND t.from_status = OLD.status AND t.to_status = NEW.status;
  IF n <> 1 THEN
    RAISE EXCEPTION '安全事件更新必須有且只有一筆相符的 append-only 歷史' USING ERRCODE = '45012';
  END IF;
  RETURN NULL;
END
$fn$;
ALTER FUNCTION app.require_safety_transition_history() OWNER TO app_owner;
REVOKE ALL ON FUNCTION app.require_safety_transition_history() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_safety_transition_history() TO app_api;
CREATE CONSTRAINT TRIGGER safety_events_require_transition_history
  AFTER UPDATE ON safety_events
  DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION app.require_safety_transition_history();

REVOKE INSERT ON safety_event_transitions FROM app_worker;
