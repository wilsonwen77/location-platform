from __future__ import annotations
from typing import Optional
from sqlalchemy import text
from sqlalchemy.engine import Connection
from ..domain import InventoryItem, InventorySession


class SqlInventoryReadRepository:
    """只讀 aggregate adapter；寫入前仍需補齊 actor/site 欄位映射。"""
    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def get(self, session_id: str) -> Optional[InventorySession]:
        row = self._conn.execute(text(
            "SELECT id, code, scope_zone_ids, cutoff_at, status, created_at, started_by, started_at, completed_by, completed_at, row_version "
            "FROM inventory_sessions WHERE id = CAST(:id AS uuid)"
        ), {"id": session_id}).first()
        if row is None:
            return None
        item_rows = self._conn.execute(text(
            "SELECT asset_id, expected_zone_id, result, observed_zone_id, evidence_position_id, "
            "reviewed_by, reviewed_at, note FROM inventory_items WHERE session_id = CAST(:id AS uuid) "
            "ORDER BY asset_id"
        ), {"id": session_id}).fetchall()
        items = tuple(InventoryItem(
            asset_id=str(item[0]), expected_zone_id=str(item[1]) if item[1] else None,
            result=item[2], observed_zone_id=str(item[3]) if item[3] else None,
            evidence_position_id=str(item[4]) if item[4] else None,
            reviewed_by=str(item[5]) if item[5] else None,
            reviewed_at=item[6].isoformat() if item[6] else None, note=item[7],
        ) for item in item_rows)
        return InventorySession(
            id=str(row[0]), code=row[1], scope_zone_ids=tuple(str(v) for v in (row[2] or [])),
            cutoff_at=row[3].isoformat(), status=row[4], items=items,
            created_at=row[5].isoformat() if row[5] else None,
            started_by=str(row[6]) if row[6] else None, started_at=row[7].isoformat() if row[7] else None,
            completed_by=str(row[8]) if row[8] else None, completed_at=row[9].isoformat() if row[9] else None,
            row_version=int(row[10] or 1),
        )
