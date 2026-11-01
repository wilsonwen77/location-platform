from __future__ import annotations
from typing import Optional
from sqlalchemy import text
from sqlalchemy.engine import Connection
from ..domain import Handover, HandoverItem


class SqlHandoverReadRepository:
    """只讀 aggregate adapter；寫入前仍需補齊 site/actor 欄位映射。"""
    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def get(self, handover_id: str) -> Optional[Handover]:
        row = self._conn.execute(text(
            "SELECT id, code, from_user_id, to_user_id, shift_label, status, "
            "inventory_session_id, created_at, submitted_at, accepted_at, rejected_at, row_version "
            "FROM handovers WHERE id = CAST(:id AS uuid)"
        ), {"id": handover_id}).first()
        if row is None:
            return None
        item_rows = self._conn.execute(text(
            "SELECT asset_id, condition_from, return_state_snapshot, condition_to, position_id, "
            "discrepancy_note, recomputed_return_state FROM handover_items "
            "WHERE handover_id = CAST(:id AS uuid) ORDER BY asset_id"
        ), {"id": handover_id}).fetchall()
        items = tuple(HandoverItem(
            asset_id=str(item[0]), condition_from=item[1], return_state_snapshot=item[2],
            condition_to=item[3], position_id=str(item[4]) if item[4] else None,
            discrepancy_note=item[5], recomputed_return_state=item[6],
        ) for item in item_rows)
        return Handover(
            id=str(row[0]), code=row[1], from_user_id=str(row[2]), to_user_id=str(row[3]),
            shift_label=row[4], status=row[5], inventory_session_id=str(row[6]) if row[6] else None,
            items=items, created_at=row[7].isoformat() if row[7] else None,
            submitted_at=row[8].isoformat() if row[8] else None,
            accepted_at=row[9].isoformat() if row[9] else None,
            rejected_at=row[10].isoformat() if row[10] else None, row_version=row[11],
        )
