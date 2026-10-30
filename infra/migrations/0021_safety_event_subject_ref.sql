-- 0021: PLATFORM-EVENT-SUBJECT-REF（聯盟接通總關鍵）—— safety_events 補對象/樓層/區域綁定。
-- taskId: location-platform-event-subject-ref-20261030｜risk: L（契約＋授權/對象綁定）
--
-- 目標：讓安全事件能綁「哪一位/哪一台」＋樓層/區域，解開長照/醫院 FHIR adapter 的接通斷點。
--   - subject_ref ＝ 既有 asset_id 欄（0005 已建 (tenant_id, asset_id) → assets 複合 FK）；本遷不重複造欄，
--     僅在契約/domain/API view 以 subject_ref 曝露既有 asset_id（intent §一行目標：subject_ref(=asset_id)）。
--   - external_ref：機構自有 opaque 鍵（Patient/Practitioner/Device 的機構內 id）。去敏紅線：平台不存真名，
--     asset_id↔真名對映留消費端；此欄僅為不透明字串、無 FK、不解析語意。
--   - floor_id / zone_id：事件發生樓層/區域（對齊 0013 facilities）。
--
-- 承重鐵則（對齊 0005/0013 慣例、守 QF-05a/QF-10）：
--   - 全部 nullable、不回填（向後相容舊資料：既有列三欄皆 NULL，查詢可讀不報錯）。
--   - 以 additive ALTER 為主；floor_id/zone_id 以 tenant-composite FK 綁定（MATCH SIMPLE：可空欄整條略過）：
--     tenant_id 於寫入時由 app.current_tenant() 落（見 adapters/sql.py insert），故跨租戶引用他人 floor/zone
--     於 DB FK 層即被擋（L 卡 DB 層防繞，不只靠 app 檢查）。既有 safety_events 之 RLS（FORCE，0005）繼續隔離租戶。
--   - zone 必須「實際隸屬」所綁 floor（同租戶）：採四欄/三欄複合 FK (tenant_id, floor_id, zone_id)→zones，
--     比照 0013 position_estimates_zone_fk 的 zone⊂floor 慣例，避免「floor A＋屬於 floor B 的 zone」錯配
--     （Codex 異質複審 Major）。該 FK 需 zones 具 (tenant_id, floor_id, id) 唯一鍵為目標，故補一條 additive
--     UNIQUE INDEX 於 zones（僅新增索引、不改 0013 既有欄位/約束；id 本為 PK 故必唯一）。
--   - zone 需 floor（MATCH SIMPLE 於任一欄 NULL 時略過複合 FK，故仍以 CHECK 擋「有 zone 無 floor」）。
--   - external_ref 非空且 ≤128（與契約 minLength:1/maxLength:128 及 domain 1..128 一致；DB 層兜底）。
--   - 不新增 GRANT/RLS：safety_events 既有表級 SELECT/INSERT/UPDATE 授權（0005）涵蓋新欄；RLS 政策不變。

ALTER TABLE safety_events ADD COLUMN external_ref varchar(128);
ALTER TABLE safety_events ADD COLUMN floor_id     uuid;
ALTER TABLE safety_events ADD COLUMN zone_id      uuid;

-- floor 之 tenant-composite FK（對象樓層須屬同租戶；DB 層防繞跨租戶綁定）。
ALTER TABLE safety_events ADD CONSTRAINT safety_events_floor_fk
  FOREIGN KEY (tenant_id, floor_id) REFERENCES floors (tenant_id, id);

-- zone⊂floor：zones 補 (tenant_id, floor_id, id) 唯一鍵作為複合 FK 目標（additive 索引、不改 0013 既有結構）。
CREATE UNIQUE INDEX zones_tenant_floor_id_uk ON zones (tenant_id, floor_id, id);

-- zone 之複合 FK：同租戶且 zone 實際隸屬所綁 floor（擋同租戶內的 floor/zone 錯配）。
ALTER TABLE safety_events ADD CONSTRAINT safety_events_zone_fk
  FOREIGN KEY (tenant_id, floor_id, zone_id) REFERENCES zones (tenant_id, floor_id, id);

-- zone 不得脫離 floor 單獨存在（複合 FK 於 floor_id NULL 時略過，故以 CHECK 兜底；與 0013 一致）。
ALTER TABLE safety_events ADD CONSTRAINT safety_events_zone_needs_floor
  CHECK (zone_id IS NULL OR floor_id IS NOT NULL);

-- external_ref 非空且長度 1..128（與契約/domain 對齊；DB 層兜底，杜絕空字串漂移）。
ALTER TABLE safety_events ADD CONSTRAINT safety_events_external_ref_nonempty
  CHECK (external_ref IS NULL OR char_length(external_ref) BETWEEN 1 AND 128);
