import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

const root = path.resolve(import.meta.dirname, '..', '..');
const spec = fs.readFileSync(path.resolve(root, '..', 'execution-spec', '17a_admin_openapi.yaml'), 'utf8');
const route = fs.readFileSync(path.resolve(root, 'apps', 'api-host', 'src', 'api_host', 'routes_authorization.py'), 'utf8');
const migration = fs.readFileSync(path.resolve(root, 'infra', 'migrations', '0017_authorization_catalog.sql'), 'utf8');

test('角色管理契約包含六範本、預覽、核准、啟用、指派與撤銷', () => {
  for (const token of [
    '/v1/admin/role-templates:',
    '/v1/admin/tenant-roles:',
    '/v1/admin/tenant-roles/{roleRevisionId}:preview:',
    '/v1/admin/tenant-roles/{roleRevisionId}:approve:',
    '/v1/admin/tenant-roles/{roleRevisionId}:activate:',
    '/v1/admin/role-assignments:',
    '/v1/admin/role-assignments/{assignmentId}:revoke:',
  ]) assert.match(spec, new RegExp(token.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));
  for (const code of ['tenant_admin', 'site_manager', 'shift_lead', 'operator', 'auditor_viewer', 'restricted_external']) {
    assert.match(spec, new RegExp(code));
    assert.match(migration, new RegExp(code));
  }
  assert.match(route, /register_authorization_routes/);
  assert.match(migration, /ENABLE ROW LEVEL SECURITY/);
  assert.match(migration, /FORCE ROW LEVEL SECURITY/);
  assert.match(migration, /proposed_by <> approved_by/);
});
