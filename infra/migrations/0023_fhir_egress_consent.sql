-- 0023: PLATFORM-FHIR-EGRESS-GATEWAY —— 對外 FHIR 出口的租戶同意閘（consent gate，fail-closed）。
-- taskId: location-platform-fhir-egress-gateway-20261030｜risk: L（對外互通＋個資外送邊界）
--
-- intent 明文要求：需「租戶同意」才輸出（consent gate，fail-closed）；未同意→不出。
-- 本表＝最小 consent gate（非授權大門；OAuth/Consent server 屬 L5 另卡）。控制中樞核可 D4（2026-10-30）。
-- 承重：tenant-scoped、FORCE RLS、tenant-composite FK；fail-closed＝無 active 列即視為未同意、不得輸出。
-- 與定位核心隔離：此表服務 FHIR egress gateway（modules/integration），不碰 positioning/safety 核心結構。

CREATE TABLE fhir_egress_consent (
  id               uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id  uuid NOT NULL,
  tenant_id        uuid NOT NULL,
  scope            varchar(32) NOT NULL DEFAULT 'safety_flag'
                     CHECK (scope IN ('safety_flag')),   -- phase1 僅安全 Flag 出口；其餘 scope 次階段
  active           boolean NOT NULL DEFAULT false,       -- fail-closed：預設未同意
  granted_at       timestamptz,
  granted_by       uuid,
  note             text,
  updated_at       timestamptz NOT NULL DEFAULT now(),
  created_at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, scope),                             -- 每租戶每 scope 僅一同意列
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  CHECK (active = false OR granted_at IS NOT NULL)        -- 同意必附授予時刻
);

ALTER TABLE fhir_egress_consent ENABLE ROW LEVEL SECURITY;
ALTER TABLE fhir_egress_consent FORCE ROW LEVEL SECURITY;
CREATE POLICY fhir_egress_consent_tenant_isolation ON fhir_egress_consent
  USING (installation_id = app.current_installation() AND tenant_id = app.current_tenant())
  WITH CHECK (installation_id = app.current_installation() AND tenant_id = app.current_tenant());
ALTER TABLE fhir_egress_consent OWNER TO app_owner;

-- 同意由租戶管理（可更新 active 旗標）；不授 DELETE（以 active=false 撤回、保留稽核）。
GRANT SELECT, INSERT, UPDATE ON fhir_egress_consent TO app_api;
