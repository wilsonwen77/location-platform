-- PLATFORM-T03 R2 migration 0006：稽核與發件匣。
-- 兩者 append-only；audit 具 hash chain 欄位；outbox 用 03 §5 固定 envelope。

-- ── 稽核（append-only；不存機密原文，只存遮罩摘要）──────────
CREATE TABLE audit_log (
  id              uuid NOT NULL DEFAULT uuidv7(),
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  actor_id        uuid,
  actor_kind      varchar(16) NOT NULL DEFAULT 'principal' CHECK (actor_kind IN ('principal','service','system','simulator')),
  action          varchar(96) NOT NULL,
  resource_type   varchar(64) NOT NULL,
  resource_id     varchar(128),
  occurred_at     timestamptz NOT NULL DEFAULT now(),
  prev_hash       char(64),
  entry_hash      char(64) NOT NULL,
  masked_detail   jsonb NOT NULL DEFAULT '{}'::jsonb,
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id)
);
CREATE INDEX audit_log_lookup ON audit_log (tenant_id, resource_type, occurred_at DESC);

-- ── 發件匣（03 §5 envelope；append-only，published_at 可更新）──
CREATE TABLE outbox (
  event_id          uuid NOT NULL DEFAULT uuidv7(),
  event_type        varchar(128) NOT NULL,
  schema_version    integer NOT NULL DEFAULT 1 CHECK (schema_version >= 1),
  installation_id   uuid NOT NULL,
  tenant_id         uuid NOT NULL,
  site_id           uuid,
  aggregate_type    varchar(64) NOT NULL,
  aggregate_id      uuid NOT NULL,
  aggregate_version bigint NOT NULL CHECK (aggregate_version >= 1),
  occurred_at       timestamptz NOT NULL DEFAULT now(),
  trace_id          varchar(128),
  payload           jsonb NOT NULL DEFAULT '{}'::jsonb,
  published_at      timestamptz,
  created_at        timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (event_id),
  UNIQUE (tenant_id, event_id),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id)
);
CREATE INDEX outbox_unpublished ON outbox (tenant_id, occurred_at) WHERE published_at IS NULL;

-- ── RLS ────────────────────────────────────────────────────
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['audit_log','outbox'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY %1$s_tenant_isolation ON %1$I
      USING (installation_id = app.current_installation() AND tenant_id = app.current_tenant())
      WITH CHECK (installation_id = app.current_installation() AND tenant_id = app.current_tenant())$p$, t);
  END LOOP;
END
$$;

ALTER TABLE audit_log OWNER TO app_owner;
ALTER TABLE outbox    OWNER TO app_owner;

-- audit append-only：SELECT/INSERT，無 UPDATE/DELETE（含敏感讀取也要能寫稽核）。
GRANT SELECT, INSERT ON audit_log TO app_api, app_worker;
-- outbox：寫入 INSERT；worker 標記 published_at 用 UPDATE；不給 DELETE。outbox 非 append-only（發件需標記已發），故不掛 trigger，但只開放 published_at 欄位 UPDATE。
GRANT SELECT, INSERT ON outbox TO app_api, app_worker;
GRANT UPDATE (published_at) ON outbox TO app_worker;

-- audit append-only 強制（05 §12.5）：禁 UPDATE/DELETE，連 owner 也擋（Codex R1 Major）。
CREATE TRIGGER audit_log_append_only
  BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION app.forbid_mutation();
