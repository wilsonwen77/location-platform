-- PLATFORM-T03 R2 migration 0001：擴充、角色分離、RLS 情境輔助。
-- 以 bootstrap superuser 執行（CREATE EXTENSION / CREATE ROLE 需要權限）。
-- 表物件之後 OWNER 設為 app_owner（非 superuser），FORCE RLS 才對 owner 也生效。
-- 固定映像：postgis/postgis@sha256:60f6ad1d...b8677（PostgreSQL 18.6＋PostGIS 3.6.4，docs/decisions/0003）。

CREATE EXTENSION IF NOT EXISTS postgis;

-- 角色分離（05 §12.4）：
--   app_owner    擁有所有 schema 物件；非 superuser、非 BYPASSRLS → FORCE RLS 對它也生效。
--   app_migration 執行 migration 的角色（本輪由 superuser 代跑，保留角色供日後切換）。
--   app_api / app_worker 只拿 GRANT；非 owner、非 superuser、非 BYPASSRLS。
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_owner') THEN
    CREATE ROLE app_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_migration') THEN
    CREATE ROLE app_migration NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_api') THEN
    CREATE ROLE app_api NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_worker') THEN
    CREATE ROLE app_worker NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
  END IF;
END
$$;

-- 情境 schema：RLS 只信任這些 transaction-local GUC（app.*），缺值回 NULL → 比對不中 → 拒絕（fail closed）。
CREATE SCHEMA IF NOT EXISTS app AUTHORIZATION app_owner;

CREATE OR REPLACE FUNCTION app.current_installation() RETURNS uuid
  LANGUAGE sql STABLE AS $fn$ SELECT nullif(current_setting('app.installation_id', true), '')::uuid $fn$;

CREATE OR REPLACE FUNCTION app.current_tenant() RETURNS uuid
  LANGUAGE sql STABLE AS $fn$ SELECT nullif(current_setting('app.tenant_id', true), '')::uuid $fn$;

CREATE OR REPLACE FUNCTION app.current_user_id() RETURNS uuid
  LANGUAGE sql STABLE AS $fn$ SELECT nullif(current_setting('app.user_id', true), '')::uuid $fn$;

CREATE OR REPLACE FUNCTION app.current_site_ids() RETURNS uuid[]
  LANGUAGE sql STABLE AS $fn$
    SELECT CASE
      WHEN nullif(current_setting('app.site_ids', true), '') IS NULL THEN NULL
      ELSE string_to_array(current_setting('app.site_ids', true), ',')::uuid[]
    END
  $fn$;

ALTER FUNCTION app.current_installation() OWNER TO app_owner;
ALTER FUNCTION app.current_tenant() OWNER TO app_owner;
ALTER FUNCTION app.current_user_id() OWNER TO app_owner;
ALTER FUNCTION app.current_site_ids() OWNER TO app_owner;

-- append-only 不可繞過的最後防線（05 §12.5：reading/transition/transmission/audit 更正用補償紀錄）。
-- 以 trigger 擋 UPDATE/DELETE，連 table owner(app_owner) 也擋得住；穩定錯誤碼 0A000。
CREATE OR REPLACE FUNCTION app.forbid_mutation() RETURNS trigger
  LANGUAGE plpgsql AS $fn$
BEGIN
  RAISE EXCEPTION 'append-only 表 % 不允許 %（更正請用補償紀錄）', TG_TABLE_NAME, TG_OP
    USING ERRCODE = '0A000';
END
$fn$;
ALTER FUNCTION app.forbid_mutation() OWNER TO app_owner;

-- 執行用角色只能使用 schema 與情境函式，不能改。
GRANT USAGE ON SCHEMA app TO app_api, app_worker;
GRANT EXECUTE ON FUNCTION
  app.current_installation(), app.current_tenant(), app.current_user_id(), app.current_site_ids()
  TO app_api, app_worker;

GRANT USAGE ON SCHEMA public TO app_api, app_worker;
