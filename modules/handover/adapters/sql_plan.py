"""SQL 施工計畫：等 migration 與 RLS 完成後，才由 API adapter 執行。"""
from dataclasses import dataclass


@dataclass(frozen=True)
class HandoverSqlPlan:
    select_handover: str = "SELECT id, code, from_user_id, to_user_id, status, row_version FROM handovers WHERE id = :id"
    insert_handover: str = "INSERT INTO handovers (id, code, from_user_id, to_user_id, shift_label, status) VALUES (:id, :code, :from_user_id, :to_user_id, :shift_label, :status)"
    update_handover: str = "UPDATE handovers SET status = :status, row_version = row_version + 1 WHERE id = :id AND row_version = :expected_version"
    requires_transaction: bool = True
    requires_rls_context: bool = True
