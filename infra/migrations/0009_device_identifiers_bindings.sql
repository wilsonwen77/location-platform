-- PLATFORM-T06A migration 0009：device_identifiers（字典 §4.3）＋ asset_device_bindings（§4.4）。
-- 綁定模型地基；domain/application（T06B）與 /v1/bindings HTTP（T06C）另案，本檔只建 schema＋約束＋RLS。
-- 設計鐵則（與 0002/0003 一致）：
--   * 複合租戶 FK（攜 tenant scope）：跨租戶引用找不到 → SQLSTATE 23503（守租戶安全，05 §12.2）。
--   * FORCE RLS + app.* 情境 GUC：缺值→NULL→比對不中→拒絕（fail closed）；owner 也受 FORCE 約束。
--   * 識別碼有效期不可重疊（§4.3）：EXCLUDE USING gist（btree_gist 支援 uuid/text 等值 + tstzrange 重疊）。
--   * 查找唯一（§4.3）：unique(tenant_id,identifier_type,normalized_value_hash,valid_from)，
--     跨 device 也擋，避免同一識別碼同時綁兩機。
--   * 同一 device 有效 primary_tag 僅一筆（§4.4）：partial unique（valid_until IS NULL）。
--   * 解綁＝填 valid_until（不刪）：故只授 SELECT/INSERT/UPDATE，不授 DELETE。
-- 註：字典 §4.4 bound_by「FK users」＝本平台身分表 principals（0002；無 users 表）。採複合 FK
--     (tenant_id,bound_by)→principals(tenant_id,id)，守租戶安全；此對應為可逆設計決策，見 T06A manifest。

CREATE EXTENSION IF NOT EXISTS btree_gist;

-- ── device_identifiers（§4.3）────────────────────────────────
CREATE TABLE device_identifiers (
  id                    uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id       uuid NOT NULL,
  tenant_id             uuid NOT NULL,
  device_id             uuid NOT NULL,
  identifier_type       varchar(24) NOT NULL
                          CHECK (identifier_type IN ('ble_mac','ble_public_id','imei','serial','app_instance','uwb_eui')),
  normalized_value_hash bytea NOT NULL,          -- HMAC-SHA-256 後查找用（雜湊邏輯屬 T06B domain）
  display_suffix        varchar(8) NOT NULL,     -- UI 只顯示末碼
  valid_from            timestamptz NOT NULL DEFAULT now(),
  valid_until           timestamptz,
  created_at            timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),                        -- 供別表複合 FK 目標
  CONSTRAINT device_identifiers_valid_window CHECK (valid_until IS NULL OR valid_until > valid_from),
  CONSTRAINT device_identifiers_lookup_unique UNIQUE (tenant_id, identifier_type, normalized_value_hash, valid_from),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, device_id) REFERENCES devices (tenant_id, id),
  -- 同 tenant+device+type 的有效期間不可重疊（§4.3）；tstzrange 半開 [from,until)，until 為 NULL＝開放到無限。
  CONSTRAINT device_identifiers_no_overlap EXCLUDE USING gist (
    tenant_id WITH =,
    device_id WITH =,
    (identifier_type::text) WITH =,
    tstzrange(valid_from, valid_until) WITH &&
  )
);

CREATE INDEX device_identifiers_device ON device_identifiers (tenant_id, device_id, identifier_type);

-- ── asset_device_bindings（§4.4）─────────────────────────────
CREATE TABLE asset_device_bindings (
  id              uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id uuid NOT NULL,
  tenant_id       uuid NOT NULL,
  asset_id        uuid NOT NULL,
  device_id       uuid NOT NULL,
  binding_role    varchar(24) NOT NULL
                    CHECK (binding_role IN ('primary_tag','companion_mobile','tracker','gateway_owner')),
  valid_from      timestamptz NOT NULL DEFAULT now(),
  valid_until     timestamptz,
  bound_by        uuid NOT NULL,
  bind_method     varchar(16) NOT NULL
                    CHECK (bind_method IN ('manual','qr','nfc','admin','import')),
  verification    jsonb NOT NULL DEFAULT '{}'::jsonb,   -- 掃描證據摘要，不放原始祕密
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),
  CONSTRAINT asset_device_bindings_valid_window CHECK (valid_until IS NULL OR valid_until > valid_from),
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, asset_id) REFERENCES assets (tenant_id, id),
  FOREIGN KEY (tenant_id, device_id) REFERENCES devices (tenant_id, id),
  FOREIGN KEY (tenant_id, bound_by) REFERENCES principals (tenant_id, id)
);

-- 同一 device 的有效 primary_tag 只能一筆（§4.4；解綁填 valid_until 後釋放）。
CREATE UNIQUE INDEX asset_device_bindings_one_active_primary
  ON asset_device_bindings (tenant_id, device_id)
  WHERE binding_role = 'primary_tag' AND valid_until IS NULL;
CREATE INDEX asset_device_bindings_asset ON asset_device_bindings (tenant_id, asset_id, valid_until);

-- ── RLS ────────────────────────────────────────────────────
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['device_identifiers','asset_device_bindings'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY %1$s_tenant_isolation ON %1$I
      USING (installation_id = app.current_installation() AND tenant_id = app.current_tenant())
      WITH CHECK (installation_id = app.current_installation() AND tenant_id = app.current_tenant())$p$, t);
  END LOOP;
END
$$;

ALTER TABLE device_identifiers    OWNER TO app_owner;
ALTER TABLE asset_device_bindings OWNER TO app_owner;

-- 解綁以 UPDATE 填 valid_until，不刪→不授 DELETE。
GRANT SELECT, INSERT, UPDATE ON device_identifiers, asset_device_bindings TO app_api;
GRANT SELECT ON device_identifiers, asset_device_bindings TO app_worker;
