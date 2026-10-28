-- PLATFORM-AUTHZ-HARDENING-0020：把 RBAC 四眼核准／不可變版本的安全不變量「下沉 DB 信任邊界」。
-- 對應 codex-reaudit-authz.txt Critical C2 的 4 條 app_api 繞過路徑（活證：
-- qf/evidence/REAUDIT/round1-red-C2-20261028.md）。
-- 設計：expand-only，不改 0017；全部以 trigger／REVOKE／SECURITY DEFINER 強制，
-- 連 app_api（NOBYPASSRLS 非 owner）直接下 SQL 也繞不過（R3）。回滾＝DROP 本檔物件＋
-- 還原 role_capability_grants 的 app_api DML 授權。
--
-- 穩定錯誤碼（供對手式活證比對）：
--   45002 = 轉入 APPROVED 缺合法核准紀錄 / 對非核准版本套用授權
--   45003 = 已核准/啟用版本內容不可變
--   45004 = 離開 DRAFT 後的 revision capability 已凍結
--   45005 = 核准紀錄 approver 必須＝當前已驗證身分（禁冒名偽造核准）
--   42501 = REVOKE 後 app_api 直接寫 role_capability_grants 無權（insufficient_privilege）

-- ── C2-C 擋：核准紀錄綁定當前已驗證身分 ──────────────────────────────
CREATE OR REPLACE FUNCTION app.enforce_role_approval_identity() RETURNS trigger
  LANGUAGE plpgsql AS $fn$
BEGIN
  IF app.current_user_id() IS NULL OR NEW.approver_id <> app.current_user_id() THEN
    RAISE EXCEPTION '核准人必須為當前已驗證身分，禁止冒名偽造核准'
      USING ERRCODE = '45005';
  END IF;
  RETURN NEW;
END
$fn$;
ALTER FUNCTION app.enforce_role_approval_identity() OWNER TO app_owner;
CREATE TRIGGER tenant_role_revision_approvals_identity
  BEFORE INSERT ON tenant_role_revision_approvals
  FOR EACH ROW EXECUTE FUNCTION app.enforce_role_approval_identity();

-- ── C2-A 擋：角色修訂狀態機 + 不可變版本（BEFORE UPDATE）──────────────
CREATE OR REPLACE FUNCTION app.enforce_role_revision_invariants() RETURNS trigger
  LANGUAGE plpgsql AS $fn$
DECLARE has_approval boolean;
BEGIN
  -- 已核准/已啟用版本內容不可變
  IF OLD.status IN ('APPROVED','ACTIVE') THEN
    IF NEW.content_hash <> OLD.content_hash
       OR NEW.scope::text <> OLD.scope::text
       OR NEW.role_code <> OLD.role_code
       OR NEW.reason <> OLD.reason
       OR NEW.proposed_by <> OLD.proposed_by
       OR COALESCE(NEW.template_code,'')    <> COALESCE(OLD.template_code,'')
       OR COALESCE(NEW.template_version,-1) <> COALESCE(OLD.template_version,-1) THEN
      RAISE EXCEPTION '已核准或已啟用的角色版本內容不可變（id=%）', NEW.id
        USING ERRCODE = '45003';
    END IF;
  END IF;

  -- C#2（round3）：狀態機單向化，禁止回退——否則可 APPROVED→DRAFT 改 caps 留舊 hash→
  -- DRAFT→APPROVED 重用舊核准。合法轉移（DRAFT→預覽/核准→啟用→RETIRED）不受影響。
  IF NEW.status = 'DRAFT' AND OLD.status <> 'DRAFT' THEN
    RAISE EXCEPTION '角色版本不得回退為 DRAFT（%→DRAFT, id=%）', OLD.status, NEW.id
      USING ERRCODE = '45002';
  END IF;
  IF OLD.status = 'ACTIVE'
     AND NEW.status IN ('DRAFT','IMPACT_PREVIEW','PENDING_APPROVAL','APPROVED') THEN
    RAISE EXCEPTION 'ACTIVE 版本不得回退（ACTIVE→%, id=%）', NEW.status, NEW.id
      USING ERRCODE = '45002';
  END IF;
  IF OLD.status = 'APPROVED'
     AND NEW.status IN ('DRAFT','IMPACT_PREVIEW','PENDING_APPROVAL') THEN
    RAISE EXCEPTION 'APPROVED 版本不得回退（APPROVED→%, id=%）', NEW.status, NEW.id
      USING ERRCODE = '45002';
  END IF;

  -- 轉入 APPROVED 必須有「不同真人、內容相符」的核准紀錄，且 approved_by 吻合
  IF NEW.status = 'APPROVED' AND OLD.status IS DISTINCT FROM 'APPROVED' THEN
    SELECT EXISTS (
      SELECT 1 FROM tenant_role_revision_approvals a
      WHERE a.tenant_id = NEW.tenant_id
        AND a.revision_id = NEW.id
        AND a.content_hash = NEW.content_hash
        AND a.approver_id <> NEW.proposed_by
        AND a.approver_id = NEW.approved_by
    ) INTO has_approval;
    IF NOT has_approval THEN
      RAISE EXCEPTION '轉入 APPROVED 需有不同真人且內容相符的核准紀錄（id=%）', NEW.id
        USING ERRCODE = '45002';
    END IF;
  END IF;

  RETURN NEW;
END
$fn$;
ALTER FUNCTION app.enforce_role_revision_invariants() OWNER TO app_owner;
CREATE TRIGGER tenant_role_revisions_invariants
  BEFORE UPDATE ON tenant_role_revisions
  FOR EACH ROW EXECUTE FUNCTION app.enforce_role_revision_invariants();

-- ── C2-B 擋：revision capability 離開 DRAFT 後凍結 ─────────────────────
CREATE OR REPLACE FUNCTION app.freeze_revision_capabilities() RETURNS trigger
  LANGUAGE plpgsql AS $fn$
DECLARE parent_status text;
BEGIN
  -- M2（round3）：UPDATE/DELETE 時檢查 OLD 父版本，禁止把 cap 從非 DRAFT（APPROVED/ACTIVE）版本搬走/刪除。
  IF TG_OP IN ('UPDATE','DELETE') THEN
    SELECT status INTO parent_status FROM tenant_role_revisions
      WHERE tenant_id = OLD.tenant_id AND id = OLD.revision_id;
    IF parent_status IS DISTINCT FROM 'DRAFT' THEN
      RAISE EXCEPTION '角色版本離開 DRAFT 後 capability 已凍結（來源 revision=%, status=%）',
        OLD.revision_id, parent_status USING ERRCODE = '45004';
    END IF;
  END IF;
  -- INSERT/UPDATE 時檢查 NEW 父版本，禁止寫入非 DRAFT 版本。
  IF TG_OP IN ('INSERT','UPDATE') THEN
    SELECT status INTO parent_status FROM tenant_role_revisions
      WHERE tenant_id = NEW.tenant_id AND id = NEW.revision_id;
    IF parent_status IS DISTINCT FROM 'DRAFT' THEN
      RAISE EXCEPTION '角色版本離開 DRAFT 後 capability 已凍結（目標 revision=%, status=%）',
        NEW.revision_id, parent_status USING ERRCODE = '45004';
    END IF;
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END
$fn$;
ALTER FUNCTION app.freeze_revision_capabilities() OWNER TO app_owner;
CREATE TRIGGER tenant_role_revision_capabilities_freeze
  BEFORE INSERT OR UPDATE OR DELETE ON tenant_role_revision_capabilities
  FOR EACH ROW EXECUTE FUNCTION app.freeze_revision_capabilities();

-- ── C2-D 擋：runtime 授權改走 SECURITY DEFINER，收回 app_api 直接 DML ──
-- 啟用時套用授權改由受信任函式執行；app_api 不再能直接增刪 role_capability_grants，
-- 直接寫入以 42501 insufficient_privilege 被擋。函式本身再驗版本狀態與租戶邊界。
CREATE OR REPLACE FUNCTION app.apply_role_revision_grants(p_role_id uuid, p_revision_id uuid)
  RETURNS void LANGUAGE plpgsql SECURITY DEFINER
  SET search_path = app, public AS $fn$
DECLARE rev_status text; rev_tenant uuid; rev_role_code text; rev_scope jsonb;
        bound_role_id uuid; active_scope jsonb;
BEGIN
  -- round3：鎖定修訂列，防 TOCTOU（M1）。
  SELECT status, tenant_id, role_code, scope
    INTO rev_status, rev_tenant, rev_role_code, rev_scope
    FROM tenant_role_revisions
    WHERE id = p_revision_id
      AND installation_id = app.current_installation()
      AND tenant_id = app.current_tenant()
    FOR UPDATE;
  IF rev_status IS NULL THEN
    RAISE EXCEPTION '角色版本不存在或不屬當前租戶' USING ERRCODE = '42501';
  END IF;
  IF rev_status NOT IN ('APPROVED','IMPACT_PREVIEW','ACTIVE') THEN
    RAISE EXCEPTION '僅能對已核准或預覽通過的版本套用授權（status=%）', rev_status
      USING ERRCODE = '45002';
  END IF;
  -- C#3（round3）：p_role_id 必須對應 revision.role_code 在當前租戶的角色，
  -- 否則高權版本可被套到別的角色提權（APPROVED 路徑會跳過淨新增檢查，風險尤大）。
  SELECT id INTO bound_role_id FROM tenant_roles
    WHERE installation_id = app.current_installation()
      AND tenant_id = rev_tenant AND code = rev_role_code
    FOR UPDATE;
  IF bound_role_id IS NULL OR bound_role_id <> p_role_id THEN
    RAISE EXCEPTION 'p_role_id 必須對應 revision.role_code 的角色（防跨角色提權）(role_code=%, bound=%, got=%)',
      rev_role_code, bound_role_id, p_role_id USING ERRCODE = '45002';
  END IF;
  -- 鎖定該角色現有授權列，防併發 TOCTOU（M1）。
  PERFORM 1 FROM role_capability_grants
    WHERE installation_id = app.current_installation()
      AND tenant_id = rev_tenant AND role_id = p_role_id FOR UPDATE;
  -- C2-E + M1（round3）：非 APPROVED 版本不得套用「淨新增有效權限」或放寬 scope。
  -- 淨新增對照該 role 目前 active 有效權限（＝已鎖的 grants，僅本 definer 能寫，等同 ACTIVE 版本）；
  -- scope 對照當前 ACTIVE 版本，放寬/改變即須走 APPROVED 四眼。IMPACT_PREVIEW 僅零新增且 scope 不變可直接套。
  IF rev_status <> 'APPROVED' THEN
    IF EXISTS (
      SELECT 1 FROM tenant_role_revision_capabilities c
      WHERE c.tenant_id = rev_tenant AND c.revision_id = p_revision_id
        AND NOT EXISTS (
          SELECT 1 FROM role_capability_grants g
          WHERE g.installation_id = app.current_installation()
            AND g.tenant_id = rev_tenant AND g.role_id = p_role_id
            AND g.capability_code = c.capability_code)
    ) THEN
      RAISE EXCEPTION '未經四眼核准的版本不得新增有效權限（status=%, role=%）', rev_status, p_role_id
        USING ERRCODE = '45002';
    END IF;
    SELECT scope INTO active_scope FROM tenant_role_revisions
      WHERE tenant_id = rev_tenant AND role_code = rev_role_code AND status = 'ACTIVE'
      ORDER BY updated_at DESC LIMIT 1;
    IF active_scope IS NOT NULL AND active_scope::text <> rev_scope::text THEN
      RAISE EXCEPTION '未經四眼核准不得變更 scope（role_code=%, active=%, new=%）',
        rev_role_code, active_scope::text, rev_scope::text USING ERRCODE = '45002';
    END IF;
  END IF;
  DELETE FROM role_capability_grants
    WHERE installation_id = app.current_installation()
      AND tenant_id = rev_tenant AND role_id = p_role_id;
  INSERT INTO role_capability_grants (installation_id, tenant_id, role_id, capability_code)
    SELECT app.current_installation(), rev_tenant, p_role_id, capability_code
      FROM tenant_role_revision_capabilities
      WHERE tenant_id = rev_tenant AND revision_id = p_revision_id;
END
$fn$;
ALTER FUNCTION app.apply_role_revision_grants(uuid, uuid) OWNER TO app_owner;
REVOKE ALL ON FUNCTION app.apply_role_revision_grants(uuid, uuid) FROM public;
GRANT EXECUTE ON FUNCTION app.apply_role_revision_grants(uuid, uuid) TO app_api;

REVOKE INSERT, DELETE ON role_capability_grants FROM app_api;
