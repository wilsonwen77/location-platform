#!/usr/bin/env bash
# PLATFORM-T15-DEPLOY-SLICE3A：把 infra/migrations/0*.sql 送進本機 compose dev db。
#
# 前置：compose dev stack 已跑（db container 名預設 location-platform-dev-db-1）。
#   cd D:/location/platform
#   QF_LIVE_OK=1 docker compose -f infra/compose/dev.yml up -d
#
# 用法：
#   bash scripts/apply-local-migrations.sh
#
# 可用 env：
#   LOC_DB_CONTAINER（預設 location-platform-dev-db-1）
#   POSTGRES_USER（預設 location）
#   POSTGRES_DB（預設 location）
#
# 不碰正式 DB；只對本機 compose dev stack 的 postgis 跑；
# 不自改 migration SQL 內容。

set -euo pipefail

CONTAINER="${LOC_DB_CONTAINER:-location-platform-dev-db-1}"
DB_USER="${POSTGRES_USER:-location}"
DB_NAME="${POSTGRES_DB:-location}"

PLATFORM_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MIG_DIR="$PLATFORM_ROOT/infra/migrations"

if ! docker inspect "$CONTAINER" >/dev/null 2>&1; then
    echo "✗ container '$CONTAINER' 不存在；先跑 docker compose up"
    exit 2
fi

echo "==> target container: $CONTAINER"
echo "==> db: $DB_USER@$DB_NAME"
echo "==> migrations dir: $MIG_DIR"
echo

total=0
ok=0

for f in "$MIG_DIR"/0*.sql; do
    base="$(basename "$f")"
    total=$((total + 1))
    printf "[%02d] %s ... " "$total" "$base"
    if docker exec -i "$CONTAINER" psql \
        -U "$DB_USER" -d "$DB_NAME" \
        -v ON_ERROR_STOP=1 \
        --quiet \
        < "$f" >/dev/null 2>&1; then
        echo "OK"
        ok=$((ok + 1))
    else
        echo "FAIL"
        echo
        echo "✗ migration $base 失敗；重跑單檔看完整錯誤："
        echo "    docker exec -i $CONTAINER psql -U $DB_USER -d $DB_NAME -v ON_ERROR_STOP=1 < $f"
        exit 1
    fi
done

echo
echo "==== migration summary: $ok/$total applied ===="

echo
echo "==> verifying key tables exist"
docker exec -i "$CONTAINER" psql -U "$DB_USER" -d "$DB_NAME" --quiet -c "\dt" 2>&1 \
    | grep -E "tenants|principals|safety_events|safety_event_transitions|safety_confirmation_qualifications" \
    || { echo "✗ 核心表檢查失敗"; exit 1; }

echo
echo "✅ all $ok migrations applied, core tables present"
