"""handover SQL 寫入 adapter；只接受已驗證的站點與操作者情境。"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..domain import AggregateVersionConflict, Handover


@dataclass(frozen=True)
class HandoverWriteContext:
    site_id: str


class SqlHandoverWriteRepository:
    """將交接 aggregate 寫入 0027 schema；交易由呼叫端控制。"""

    def __init__(self, conn: Connection, context: HandoverWriteContext) -> None:
        self._conn = conn
        self._context = context

    def save(self, handover: Handover) -> None:
        self._conn.execute(text(
            """INSERT INTO handovers
            (id, installation_id, tenant_id, site_id, code, from_user_id, to_user_id,
             shift_label, inventory_session_id, status, rejection_reason, created_at,
             submitted_at, accepted_at, rejected_at, row_version)
            VALUES (CAST(:id AS uuid), app.current_installation(), app.current_tenant(),
                    CAST(:site_id AS uuid), :code, CAST(:from_user_id AS uuid),
                    CAST(:to_user_id AS uuid), :shift_label,
                    CAST(:inventory_session_id AS uuid), :status, :rejection_reason,
                    CAST(:created_at AS timestamptz), CAST(:submitted_at AS timestamptz),
                    CAST(:accepted_at AS timestamptz), CAST(:rejected_at AS timestamptz),
                    :row_version)
            ON CONFLICT (id) DO UPDATE SET
              status = EXCLUDED.status, rejection_reason = EXCLUDED.rejection_reason,
              submitted_at = EXCLUDED.submitted_at, accepted_at = EXCLUDED.accepted_at,
              rejected_at = EXCLUDED.rejected_at,
              row_version = handovers.row_version + 1"""
        ), {
            "id": handover.id, "site_id": self._context.site_id, "code": handover.code,
            "from_user_id": handover.from_user_id, "to_user_id": handover.to_user_id,
            "shift_label": handover.shift_label, "inventory_session_id": handover.inventory_session_id,
            "status": handover.status, "rejection_reason": handover.rejection_reason,
            "created_at": handover.created_at, "submitted_at": handover.submitted_at,
            "accepted_at": handover.accepted_at, "rejected_at": handover.rejected_at,
            "row_version": handover.row_version,
        })
        for item in handover.items:
            self._conn.execute(text(
                """INSERT INTO handover_items
                (installation_id, tenant_id, handover_id, asset_id, condition_from,
                 return_state_snapshot, condition_to, position_id, discrepancy_note,
                 recomputed_return_state)
                VALUES (app.current_installation(), app.current_tenant(), CAST(:handover_id AS uuid),
                        CAST(:asset_id AS uuid), :condition_from, :return_state_snapshot,
                        :condition_to, CAST(:position_id AS uuid), :discrepancy_note,
                        :recomputed_return_state)
                ON CONFLICT (handover_id, asset_id) DO UPDATE SET
                  condition_from = EXCLUDED.condition_from,
                  return_state_snapshot = EXCLUDED.return_state_snapshot,
                  condition_to = EXCLUDED.condition_to, position_id = EXCLUDED.position_id,
                  discrepancy_note = EXCLUDED.discrepancy_note,
                  recomputed_return_state = EXCLUDED.recomputed_return_state"""
            ), {
                "handover_id": handover.id, "asset_id": item.asset_id,
                "condition_from": item.condition_from,
                "return_state_snapshot": item.return_state_snapshot,
                "condition_to": item.condition_to, "position_id": item.position_id,
                "discrepancy_note": item.discrepancy_note,
                "recomputed_return_state": item.recomputed_return_state,
            })

    def update(self, handover: Handover, expected_version: int) -> None:
        """以 row_version 做樂觀鎖更新；0 rows 一律視為版本衝突。"""
        result = self._conn.execute(text(
            """UPDATE handovers SET status = :status, rejection_reason = :rejection_reason,
                submitted_at = CAST(:submitted_at AS timestamptz),
                accepted_at = CAST(:accepted_at AS timestamptz),
                rejected_at = CAST(:rejected_at AS timestamptz),
                row_version = row_version + 1
            WHERE id = CAST(:id AS uuid) AND row_version = :expected_version"""
        ), {
            "id": handover.id, "status": handover.status,
            "rejection_reason": handover.rejection_reason,
            "submitted_at": handover.submitted_at, "accepted_at": handover.accepted_at,
            "rejected_at": handover.rejected_at, "expected_version": expected_version,
        })
        if getattr(result, "rowcount", 0) != 1:
            raise AggregateVersionConflict("交接版本已變更，請重新讀取後再操作")
        for item in handover.items:
            self._conn.execute(text(
                """INSERT INTO handover_items
                (installation_id, tenant_id, handover_id, asset_id, condition_from,
                 return_state_snapshot, condition_to, position_id, discrepancy_note,
                 recomputed_return_state)
                VALUES (app.current_installation(), app.current_tenant(), CAST(:handover_id AS uuid),
                        CAST(:asset_id AS uuid), :condition_from, :return_state_snapshot,
                        :condition_to, CAST(:position_id AS uuid), :discrepancy_note,
                        :recomputed_return_state)
                ON CONFLICT (handover_id, asset_id) DO UPDATE SET
                  condition_from = EXCLUDED.condition_from,
                  return_state_snapshot = EXCLUDED.return_state_snapshot,
                  condition_to = EXCLUDED.condition_to, position_id = EXCLUDED.position_id,
                  discrepancy_note = EXCLUDED.discrepancy_note,
                  recomputed_return_state = EXCLUDED.recomputed_return_state"""
            ), {
                "handover_id": handover.id, "asset_id": item.asset_id,
                "condition_from": item.condition_from,
                "return_state_snapshot": item.return_state_snapshot,
                "condition_to": item.condition_to, "position_id": item.position_id,
                "discrepancy_note": item.discrepancy_note,
                "recomputed_return_state": item.recomputed_return_state,
            })
