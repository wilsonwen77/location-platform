"""SQL 施工計畫：只定義語句與交易需求，不在沒有 schema migration 前執行。"""
from dataclasses import dataclass


@dataclass(frozen=True)
class InventorySqlPlan:
    select_session: str = "SELECT id, code, scope_zone_ids, cutoff_at, status, row_version FROM inventory_sessions WHERE id = :id"
    insert_session: str = "INSERT INTO inventory_sessions (id, code, scope_zone_ids, cutoff_at, status) VALUES (:id, :code, :scope_zone_ids, :cutoff_at, :status)"
    update_session: str = "UPDATE inventory_sessions SET status = :status, row_version = row_version + 1 WHERE id = :id AND row_version = :expected_version"
    requires_transaction: bool = True
    requires_rls_context: bool = True
