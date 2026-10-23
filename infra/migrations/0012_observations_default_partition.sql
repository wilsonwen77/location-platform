-- 0012: observations DEFAULT 分割（PLATFORM-INGEST-PARTITION-FIX / M2）
-- 根因：0010 只建 observations_2026_10/_11（到 2026-12-01 止）。observed_at 落範圍外（2026-12+、
--       離線緩衝跨月、時鐘錯亂）→ PG 找不到分割 → 23514 → ingestion adapter 映射成整批 ValidationError
--       → 整批 202→400、裝置可能當不可重試而丟整批資料。2026-12-01 起所有進件都會遇到。
-- 修法：加 DEFAULT 分割收下所有無對應月分割之列（資料保全、不整批失敗）。
--       數值溢位/壞 UUID/壞時間格式之逐筆拒絕由 domain 層負責（本 migration 只解分割路由）。
-- 注意（維運）：日後新增具體月分割（如 observations_2026_12）時，PG 會掃描 default 分割確認無衝突列；
--       若 default 已有該月資料需先搬遷。本平台測試為拋棄式新庫，不受影響。

CREATE TABLE observations_default PARTITION OF observations DEFAULT;

-- DEFAULT 分割同屬租戶表：比照 0010 子分割，ENABLE+FORCE RLS＋同一租戶隔離 policy＋owner app_owner。
-- （RLS 不隨分割繼承，必須於每個子表明設；授權走父表 GRANT，INSERT 經父表路由，無需子表額外 GRANT。）
DO $$
DECLARE t text := 'observations_default';
BEGIN
  EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
  EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
  EXECUTE format($p$CREATE POLICY %1$s_tenant_isolation ON %1$I
    USING (installation_id = app.current_installation() AND tenant_id = app.current_tenant())
    WITH CHECK (installation_id = app.current_installation() AND tenant_id = app.current_tenant())$p$, t);
  EXECUTE format('ALTER TABLE %I OWNER TO app_owner', t);
END
$$;
