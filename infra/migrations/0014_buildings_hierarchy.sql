-- 0014: Facilities 階層新增 building 層（site→building→floor）——依已核准提案
--       execution-spec/proposals/building-hierarchy-proposal.md（Wilson 2026-10-25「D1=A」拍板）。
-- 範圍：僅行政/空間分組之階層層，不含 3D 幾何（bounds/elevation/model_url/node 屬規格 14 場景層／M15，不入本表）。
-- 對齊 0002/0013 慣例：installation_id＋tenant_id；UNIQUE(tenant_id,id)/(tenant_id,site_id,id) 供下游複合 FK；
--   FORCE RLS tenant_isolation；owner app_owner；GRANT SELECT/INSERT/UPDATE，不授 DELETE（以 status 取代刪除）。
-- 階段化（反破壞，提案 §3）：
--   expand  —— 本檔：建 buildings 表＋floors 加可空 building_id＋複合租戶 FK。
--   backfill —— 本檔：每個既有 site 建一筆預設 building（code='MAIN'），既有 floors 的 building_id 指過去。
--   contract（building_id 改 NN）＝另案，第一階段不做。
-- 相容關鍵：floors.site_id 不動；zones/observations/position_estimates 的 (tenant_id,site_id,floor_id) 複合 FK 不受影響。

-- ── expand：buildings（大樓／棟；提案 §2，僅階層不含幾何）──────────
CREATE TABLE buildings (
  id                uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id   uuid NOT NULL,
  tenant_id         uuid NOT NULL,
  site_id           uuid NOT NULL,
  code              varchar(32) NOT NULL,
  name              varchar(80) NOT NULL,
  display_order     smallint NOT NULL DEFAULT 100,
  status            varchar(16) NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive')),
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id),
  UNIQUE (tenant_id, id),                       -- 供 floors 等下游複合 FK
  UNIQUE (tenant_id, site_id, id),              -- 供 floors (tenant_id,site_id,building_id) 複合 FK
  UNIQUE (site_id, code),                        -- 站點內大樓代碼唯一
  FOREIGN KEY (installation_id, tenant_id) REFERENCES tenants (installation_id, id),
  FOREIGN KEY (tenant_id, site_id) REFERENCES sites (tenant_id, id)
);

-- ── expand：floors 加可空 building_id ＋複合租戶 FK（MATCH SIMPLE：可空欄位整條略過，與 0013 慣例一致）──
ALTER TABLE floors ADD COLUMN building_id uuid;
ALTER TABLE floors ADD CONSTRAINT floors_building_fk
  FOREIGN KEY (tenant_id, site_id, building_id)
  REFERENCES buildings (tenant_id, site_id, id) MATCH SIMPLE;

-- ── RLS（FORCE；tenant_isolation 比照 0013 floors/zones）＋ owner ──────
ALTER TABLE buildings ENABLE ROW LEVEL SECURITY;
ALTER TABLE buildings FORCE ROW LEVEL SECURITY;
CREATE POLICY buildings_tenant_isolation ON buildings
  USING (installation_id = app.current_installation() AND tenant_id = app.current_tenant())
  WITH CHECK (installation_id = app.current_installation() AND tenant_id = app.current_tenant());
ALTER TABLE buildings OWNER TO app_owner;

-- ── 授權（表級 SELECT/INSERT/UPDATE；不授 DELETE；比照 0013 floors/zones）──
GRANT SELECT, INSERT, UPDATE ON buildings TO app_api, app_worker;

-- ── backfill：每個既有 site 建預設 building（MAIN），既有 floors 指過去 ──
-- 冪等：ON CONFLICT(site_id,code) 不重覆插；floors 僅回填尚未指派（building_id IS NULL）者。
-- 新庫（尚無 site/floor）時兩句皆為無害 no-op（0 列）。backfill 於 migration 內以 owner/superuser 身分執行，繞 RLS。
INSERT INTO buildings (installation_id, tenant_id, site_id, code, name)
SELECT s.installation_id, s.tenant_id, s.id, 'MAIN', 'Main Building'
FROM sites s
ON CONFLICT (site_id, code) DO NOTHING;

UPDATE floors f
SET building_id = b.id, updated_at = now()
FROM buildings b
WHERE b.tenant_id = f.tenant_id
  AND b.site_id = f.site_id
  AND b.code = 'MAIN'
  AND f.building_id IS NULL;
