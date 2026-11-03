#!/usr/bin/env bash
# PLATFORM-T15-DEPLOY-SLICE3B：為 routes_auth_dev.py 的 alice ROSTER seed 真資料。
#
# UUID 必須與 DEV_ROSTER["alice"] 一字不差；compose db 的 location 是 superuser
# bypass RLS，可直接 INSERT；ON CONFLICT (id) DO NOTHING 讓本腳本可重跑。
#
# 前置：
#   1. compose dev stack 已跑（Slice 2c）
#   2. migration 已跑完（Slice 3a，bash scripts/apply-local-migrations.sh）
#
# 用法：
#   bash scripts/seed-dev-login.sh
#
# 可用 env：
#   LOC_DB_CONTAINER（預設 location-platform-dev-db-1）
#   POSTGRES_USER（預設 location）
#   POSTGRES_DB（預設 location）

set -euo pipefail

CONTAINER="${LOC_DB_CONTAINER:-location-platform-dev-db-1}"
DB_USER="${POSTGRES_USER:-location}"
DB_NAME="${POSTGRES_DB:-location}"

if ! docker inspect "$CONTAINER" >/dev/null 2>&1; then
    echo "✗ container '$CONTAINER' 不存在；先跑 docker compose up"
    exit 2
fi

echo "==> seeding dev-login alice into $CONTAINER / $DB_USER@$DB_NAME"

docker exec -i "$CONTAINER" psql \
    -U "$DB_USER" -d "$DB_NAME" \
    -v ON_ERROR_STOP=1 <<'SQL'
BEGIN;

-- 1. installation
INSERT INTO installations (id, code, display_name)
VALUES ('11111111-1111-1111-1111-111111111111', 'inst-dev', 'Dev Installation')
ON CONFLICT (id) DO NOTHING;

-- 2. tenant A
INSERT INTO tenants (id, installation_id, code, display_name)
VALUES ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
        '11111111-1111-1111-1111-111111111111',
        'tenant-a', 'Tenant A (Dev)')
ON CONFLICT (id) DO NOTHING;

-- 3. principal alice（subject 對應 ROSTER username）
INSERT INTO principals (id, installation_id, tenant_id, subject, display_name)
VALUES ('a0000000-0000-0000-0000-0000000000a1',
        '11111111-1111-1111-1111-111111111111',
        'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
        'alice',
        'Alice（示範：租戶 A）')
ON CONFLICT (id) DO NOTHING;

-- 4. active_context（site_id NULL = tenant-wide alice）
INSERT INTO active_contexts (id, installation_id, tenant_id, principal_id, site_id)
VALUES ('c0000000-0000-0000-0000-0000000a0001',
        '11111111-1111-1111-1111-111111111111',
        'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
        'a0000000-0000-0000-0000-0000000000a1',
        NULL)
ON CONFLICT (id) DO NOTHING;

COMMIT;

-- 驗證：四張表各回 1 筆
SELECT 'installations' AS t, count(*) AS n FROM installations WHERE id='11111111-1111-1111-1111-111111111111'
UNION ALL
SELECT 'tenants',         count(*) FROM tenants         WHERE id='aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'
UNION ALL
SELECT 'principals',      count(*) FROM principals      WHERE id='a0000000-0000-0000-0000-0000000000a1'
UNION ALL
SELECT 'active_contexts', count(*) FROM active_contexts WHERE id='c0000000-0000-0000-0000-0000000a0001';
SQL

echo
echo "✅ seed-dev-login done"
