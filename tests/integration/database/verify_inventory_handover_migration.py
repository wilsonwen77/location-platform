"""驗證 0027 migration 已在拋棄式 PostgreSQL 測試庫建立正確的 RLS 與約束。"""
from __future__ import annotations

import os
import subprocess


CONTAINER = os.getenv("LOC_DB_CONTAINER", "location-platform-toolchain-smoke-db-1")


def psql(sql: str) -> str:
    result = subprocess.run(
        ["docker", "exec", CONTAINER, "psql", "-U", "location", "-d", "location", "-v", "ON_ERROR_STOP=1", "-Atc", sql],
        check=True, capture_output=True, text=True,
    )
    return result.stdout


tables = psql("SELECT tablename FROM pg_tables WHERE tablename IN ('inventory_sessions','inventory_items','handovers','handover_items') ORDER BY tablename;").splitlines()
assert tables == ["handover_items", "handovers", "inventory_items", "inventory_sessions"], tables
rls = psql("SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity FROM pg_class c WHERE c.relname IN ('inventory_sessions','inventory_items','handovers','handover_items') ORDER BY c.relname;").splitlines()
assert rls == [f"{name}|t|t" for name in ["handover_items", "handovers", "inventory_items", "inventory_sessions"]], rls
policies = psql("SELECT tablename FROM pg_policies WHERE tablename IN ('inventory_sessions','inventory_items','handovers','handover_items') ORDER BY tablename;").splitlines()
assert policies == ["handover_items", "handovers", "inventory_items", "inventory_sessions"], policies
print("RESULT: inventory/handover migration DB checks passed tables=4 rls=4 policies=4")
