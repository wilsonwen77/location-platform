-- 0025_role_0018_misgrant_correction.sql
-- 校正 migration 0018 一次性 bootstrap 造成的「撞名誤授」。
-- 由來：R-ROLE-0018-HISTORICAL-BOOTSTRAP（PLATFORM-ROLE-TEMPLATE-SOURCE 止損發現）。
-- 凍結意圖：PLATFORM-ROLE-0018-HISTORICAL-CORRECTION-20261031（Wilson 2026-10-31 授權）。
--
-- 外科撤銷判準（三者皆符才撤 role_capability_grants 一列）：
--   (a) 能力屬標準範本能力：capability_code ∈ role_template_capabilities；
--   (b) 角色 code 撞標準範本 code：tenant_roles.code ∈ role_template_versions.code；
--   (c) 無範本來源綁定：不存在 tenant_role_revisions（role_code 同＋template_code IS NOT NULL）。
-- 正當由範本佈建（有 template_code 來源 revision）之角色一律不撤。
--
-- 權限/RLS：migration 以 bootstrap superuser 執行＝bypass RLS，可跨租戶校正（同 0018 cross-tenant 寫法）。
-- 函式 owner=app_owner、REVOKE FROM public、不 GRANT 給 app_api/app_worker（一次性管理校正、非 runtime）。
-- 可回滾：撤前落快照表 role_0018_correction_snapshot，rollback 函式可一鍵還原。

-- ── 回滾快照表（撤前快照；append、可一鍵還原）──
CREATE TABLE IF NOT EXISTS role_0018_correction_snapshot (
  id                uuid NOT NULL DEFAULT gen_random_uuid(),
  installation_id   uuid NOT NULL,
  tenant_id         uuid NOT NULL,
  role_id           uuid NOT NULL,
  capability_code   varchar(128) NOT NULL,
  orig_created_at   timestamptz NOT NULL,   -- 保存原 grant.created_at，供完整還原（Codex M2）
  correction_batch  uuid NOT NULL,
  snapshotted_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id)
);
ALTER TABLE role_0018_correction_snapshot OWNER TO app_owner;
-- 僅 owner/superuser 可存取（不 GRANT 給 app_api/app_worker）：跨租戶管理資料不進 runtime。
REVOKE ALL ON role_0018_correction_snapshot FROM PUBLIC;

-- ── 校正函式：快照 + 外科撤銷，回傳 batch id ──
-- SECURITY INVOKER（預設）：以呼叫者權限執行；由 migration/superuser 或維運 superuser 呼叫才能跨租戶。
CREATE OR REPLACE FUNCTION app.correct_0018_misgrants() RETURNS uuid
  LANGUAGE plpgsql AS $fn$
DECLARE
  v_batch uuid := gen_random_uuid();
BEGIN
  -- 原子撤銷＋快照（Codex M1）：單一 DELETE … RETURNING 以 CTE 把「被刪的那些列」直接寫入快照。
  -- 刪與快照同一 statement、同一組列：被快照者＝被刪者，無 INSERT/DELETE 併發空窗、保證可完整回滾；
  -- 連同原 created_at 一併保存（Codex M2：完整列還原）。外科判準 a∧b∧c。
  WITH deleted AS (
    DELETE FROM role_capability_grants g
    USING tenant_roles r
    WHERE r.tenant_id = g.tenant_id AND r.id = g.role_id
      AND g.capability_code IN (SELECT DISTINCT capability_code FROM role_template_capabilities)
      AND r.code IN (SELECT DISTINCT code FROM role_template_versions)
      AND NOT EXISTS (
        SELECT 1 FROM tenant_role_revisions rev
        WHERE rev.tenant_id = r.tenant_id AND rev.role_code = r.code AND rev.template_code IS NOT NULL)
    RETURNING g.installation_id, g.tenant_id, g.role_id, g.capability_code, g.created_at
  )
  INSERT INTO role_0018_correction_snapshot
    (installation_id, tenant_id, role_id, capability_code, orig_created_at, correction_batch)
  SELECT installation_id, tenant_id, role_id, capability_code, created_at, v_batch FROM deleted;
  RETURN v_batch;
END $fn$;
ALTER FUNCTION app.correct_0018_misgrants() OWNER TO app_owner;
REVOKE ALL ON FUNCTION app.correct_0018_misgrants() FROM PUBLIC;

-- ── 回滾函式：一鍵還原某 batch 的被撤 grant ──
CREATE OR REPLACE FUNCTION app.rollback_0018_correction(p_batch uuid) RETURNS integer
  LANGUAGE plpgsql AS $fn$
DECLARE
  v_n integer;
BEGIN
  -- 完整還原：連原 created_at 一併回填（Codex M2）；ON CONFLICT DO NOTHING 僅防已存在時重複（冪等）。
  INSERT INTO role_capability_grants (installation_id, tenant_id, role_id, capability_code, created_at)
  SELECT s.installation_id, s.tenant_id, s.role_id, s.capability_code, s.orig_created_at
  FROM role_0018_correction_snapshot s
  WHERE s.correction_batch = p_batch
  ON CONFLICT (tenant_id, role_id, capability_code) DO NOTHING;
  GET DIAGNOSTICS v_n = ROW_COUNT;
  RETURN v_n;
END $fn$;
ALTER FUNCTION app.rollback_0018_correction(uuid) OWNER TO app_owner;
REVOKE ALL ON FUNCTION app.rollback_0018_correction(uuid) FROM PUBLIC;

-- ── 施工/部署分離（守硬紅線「不自行套正式資料」）──
-- 本 migration 僅建「回滾快照表＋校正/回滾函式」（schema），**不自動執行撤銷**。
-- 套用本 migration 到任何環境（含正式）皆不改動任何 role_capability_grants 資料。
-- 正式環境之實際校正＝獨立、刻意、須 Wilson「正式執行」授權之一次性步驟，屆時由維運 superuser 執行：
--     SELECT app.correct_0018_misgrants();   -- 回傳 batch；必要時 SELECT app.rollback_0018_correction('<batch>');
-- 並於執行前先產出該環境真實影響清單（dry-run 選取 SQL）供 Wilson 複核。測試庫由測試腳本顯式呼叫驗證。
