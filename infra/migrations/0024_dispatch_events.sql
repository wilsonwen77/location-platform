-- 0024: PLATFORM-DISPATCH-EVENTS —— 人員(照服員)調度事件源（緊急勞動力調度、非常態監控）。
-- taskId: location-platform-dispatch-events-20261030｜risk: L（人員定位/勞動調度，隱私/勞動紅線）
-- 控制中樞核可 D1-D6（2026-10-30）。硬護欄：僅緊急調度語意；不改 facilities/zones；additive。
--
-- (A) safety_events.event_type 擴充：加 dispatch_available/dispatch_assigned/off_site（保留全部舊值、DROP+ADD 包交易）。
-- (B) dispatch_personnel_state：每人員 asset 的調度狀態（上游調度輸入；domain 偵測轉移發事件）。
--     purpose 固定 'dispatch_safety'（緊急調度用途語意、非常態監控，欄位標明）；FORCE RLS＋tenant-composite FK。
--     限 person asset：FK 僅能綁 (tenant,asset)，asset_type='person' 由 app 層驗（assets 無分型 unique 可綁）。

-- ── (A) event_type 擴充（DROP+ADD 包交易，保留 0005/0022 全部舊值＋加 3 新值）──
BEGIN;
ALTER TABLE safety_events DROP CONSTRAINT safety_events_event_type_check;
ALTER TABLE safety_events ADD CONSTRAINT safety_events_event_type_check
  CHECK (event_type IN (
    'sos','fall_suspected','immobility_suspected','temperature_high','temperature_low',
    'tamper_suspected','battery_low','battery_critical','sensor_degraded','device_offline',
    'binding_separation_suspected',
    'geofence_enter','geofence_exit','dwell',
    'dispatch_available','dispatch_assigned','off_site'
  ));
COMMIT;

-- ── (B) 人員調度狀態（每人員 asset 一列）──────────────────────────────────
CREATE TABLE dispatch_personnel_state (
  id                uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id   uuid NOT NULL,
  tenant_id         uuid NOT NULL,
  asset_id          uuid NOT NULL,
  dispatch_status   varchar(16) NOT NULL CHECK (dispatch_status IN ('available','assigned','off_site')),
  since             timestamptz NOT NULL DEFAULT now(),
  -- 用途語意固定：緊急調度安全優先、非常態監控（Contract/intent 紅線；欄位層標明）。
  purpose           varchar(24) NOT NULL DEFAULT 'dispatch_safety' CHECK (purpose IN ('dispatch_safety')),
  aggregate_version bigint NOT NULL DEFAULT 1 CHECK (aggregate_version >= 1),
  updated_at        timestamptz NOT NULL DEFAULT now(),
  created_at        timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, asset_id),                 -- 每租戶每人員一狀態列
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, asset_id) REFERENCES assets (tenant_id, id)
);

ALTER TABLE dispatch_personnel_state ENABLE ROW LEVEL SECURITY;
ALTER TABLE dispatch_personnel_state FORCE ROW LEVEL SECURITY;
CREATE POLICY dispatch_personnel_state_tenant_isolation ON dispatch_personnel_state
  USING (installation_id = app.current_installation() AND tenant_id = app.current_tenant())
  WITH CHECK (installation_id = app.current_installation() AND tenant_id = app.current_tenant());
ALTER TABLE dispatch_personnel_state OWNER TO app_owner;

GRANT SELECT, INSERT, UPDATE ON dispatch_personnel_state TO app_api, app_worker;
