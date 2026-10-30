-- 0022: PLATFORM-GEOFENCE-DWELL-EVENTS —— 電子圍籬進出＋久待事件（Wilson 情境核心）。
-- taskId: location-platform-geofence-dwell-events-20261030｜risk: L（安全規則引擎＋事件）
--
-- 目標：以既有 zones(0013) 幾何與定位流，產 geofence_enter/geofence_exit/dwell 安全事件。
-- 控制中樞核可 D1-D5（2026-10-30）。硬護欄：不改 facilities/zones 結構；僅 additive。
--
-- (A) safety_events.event_type 列舉擴充（D5）：加 geofence_enter/geofence_exit/dwell。
--     0005 之 inline CHECK 自動命名 safety_events_event_type_check；DROP 後以同名 ADD 新列舉（含全部舊值，不破舊）。
-- (B) 新 safety 域表 geofence_zone_state（D2）：每 asset 一列的圍籬狀態機持久化（confirmed/candidate zone＋時刻＋dwell 已發旗標）。
--     safety 自有新表（非 facilities/zones）；FORCE RLS 租戶隔離；tenant-composite FK 綁 assets/zones（DB 層防繞跨租戶）。

-- ── (A) event_type 列舉擴充（DROP+ADD 包進交易；第二步失敗時整段回滾，不留無 CHECK schema）──
BEGIN;
ALTER TABLE safety_events DROP CONSTRAINT safety_events_event_type_check;
ALTER TABLE safety_events ADD CONSTRAINT safety_events_event_type_check
  CHECK (event_type IN (
    'sos','fall_suspected','immobility_suspected','temperature_high','temperature_low',
    'tamper_suspected','battery_low','battery_critical','sensor_degraded','device_offline',
    'binding_separation_suspected',
    'geofence_enter','geofence_exit','dwell'
  ));
COMMIT;

-- ── (B) 圍籬狀態機持久化（每 asset 一列）────────────────────────────────────
CREATE TABLE geofence_zone_state (
  id                 uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id    uuid NOT NULL,
  tenant_id          uuid NOT NULL,
  asset_id           uuid NOT NULL,
  -- 已確認所在 zone（經 entry/exit debounce 確認）；NULL＝確認在所有圍籬外。
  confirmed_zone_id  uuid,
  confirmed_since    timestamptz,
  -- 候選 zone（去抖動用；持續 entry_dwell_sec 後才確認）。
  candidate_zone_id  uuid,
  candidate_since    timestamptz,
  -- 本次確認停留是否已發過 dwell（久待）事件，避免重複。
  dwell_emitted      boolean NOT NULL DEFAULT false,
  aggregate_version  bigint NOT NULL DEFAULT 1 CHECK (aggregate_version >= 1),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  created_at         timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, asset_id),            -- 每租戶每 asset 僅一狀態列
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, asset_id) REFERENCES assets (tenant_id, id),
  FOREIGN KEY (tenant_id, confirmed_zone_id) REFERENCES zones (tenant_id, id),
  FOREIGN KEY (tenant_id, candidate_zone_id) REFERENCES zones (tenant_id, id),
  -- confirmed/candidate 有 zone 必有對應時刻（一致性）。
  CHECK (confirmed_zone_id IS NULL OR confirmed_since IS NOT NULL),
  CHECK (candidate_zone_id IS NULL OR candidate_since IS NOT NULL)
);

-- ── RLS（FORCE；比照 0005/0013 慣例）＋ owner ─────────────────────────────
ALTER TABLE geofence_zone_state ENABLE ROW LEVEL SECURITY;
ALTER TABLE geofence_zone_state FORCE ROW LEVEL SECURITY;
CREATE POLICY geofence_zone_state_tenant_isolation ON geofence_zone_state
  USING (installation_id = app.current_installation() AND tenant_id = app.current_tenant())
  WITH CHECK (installation_id = app.current_installation() AND tenant_id = app.current_tenant());
ALTER TABLE geofence_zone_state OWNER TO app_owner;

-- 狀態列可更新（候選→確認、dwell 旗標）；不授 DELETE（以狀態表達、保留歷史於事件）。
GRANT SELECT, INSERT, UPDATE ON geofence_zone_state TO app_api, app_worker;
