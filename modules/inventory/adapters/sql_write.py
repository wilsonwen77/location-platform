"""inventory SQL 寫入 adapter。

寫入一定要在 api_host.db.request_context 建立的交易內執行；installation/tenant
由資料庫的 transaction-local context 取得，不能從 request body 讀取。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..domain import InventorySession


@dataclass(frozen=True)
class InventoryWriteContext:
    site_id: str
    actor_id: str


class SqlInventoryWriteRepository:
    """將 aggregate 寫入 0027 schema；不自行 commit/rollback。"""

    def __init__(self, conn: Connection, context: InventoryWriteContext) -> None:
        self._conn = conn
        self._context = context

    def save(self, session: InventorySession) -> None:
        params = {
            "id": session.id, "code": session.code,
            "scope_zone_ids": list(session.scope_zone_ids),
            "cutoff_at": session.cutoff_at, "status": session.status,
            "site_id": self._context.site_id, "created_by": self._context.actor_id,
            "created_at": session.created_at, "started_by": getattr(session, "started_by", None),
            "started_at": getattr(session, "started_at", None), "completed_by": getattr(session, "completed_by", None),
            "completed_at": getattr(session, "completed_at", None),
        }
        self._conn.execute(text(
            """INSERT INTO inventory_sessions
            (id, installation_id, tenant_id, site_id, code, scope_zone_ids, cutoff_at,
             status, created_by, created_at, started_by, started_at, completed_by, completed_at)
            VALUES (CAST(:id AS uuid), app.current_installation(), app.current_tenant(),
                    CAST(:site_id AS uuid), :code, CAST(:scope_zone_ids AS uuid[]),
                    CAST(:cutoff_at AS timestamptz), :status, CAST(:created_by AS uuid),
                    COALESCE(CAST(:created_at AS timestamptz), now()), CAST(:started_by AS uuid),
                    CAST(:started_at AS timestamptz), CAST(:completed_by AS uuid), CAST(:completed_at AS timestamptz))
            ON CONFLICT (id) DO UPDATE SET
              code = EXCLUDED.code, scope_zone_ids = EXCLUDED.scope_zone_ids,
              cutoff_at = EXCLUDED.cutoff_at, status = EXCLUDED.status,
              started_by = EXCLUDED.started_by, started_at = EXCLUDED.started_at,
              completed_by = EXCLUDED.completed_by, completed_at = EXCLUDED.completed_at,
              row_version = inventory_sessions.row_version + 1"""
        ), params)
        for item in session.items:
            self._conn.execute(text(
                """INSERT INTO inventory_items
                (installation_id, tenant_id, session_id, asset_id, expected_zone_id, result,
                 observed_zone_id, evidence_position_id, reviewed_by, reviewed_at, note)
                VALUES (app.current_installation(), app.current_tenant(), CAST(:session_id AS uuid),
                        CAST(:asset_id AS uuid), CAST(:expected_zone_id AS uuid), :result,
                        CAST(:observed_zone_id AS uuid), CAST(:evidence_position_id AS uuid),
                        CAST(:reviewed_by AS uuid), CAST(:reviewed_at AS timestamptz), :note)
                ON CONFLICT (session_id, asset_id) DO UPDATE SET
                  expected_zone_id = EXCLUDED.expected_zone_id, result = EXCLUDED.result,
                  observed_zone_id = EXCLUDED.observed_zone_id,
                  evidence_position_id = EXCLUDED.evidence_position_id,
                  reviewed_by = EXCLUDED.reviewed_by, reviewed_at = EXCLUDED.reviewed_at,
                  note = EXCLUDED.note"""
            ), {
                "session_id": session.id, "asset_id": item.asset_id,
                "expected_zone_id": item.expected_zone_id,
                "result": item.result, "observed_zone_id": item.observed_zone_id,
                "evidence_position_id": item.evidence_position_id,
                "reviewed_by": item.reviewed_by, "reviewed_at": item.reviewed_at,
                "note": item.note,
            })

    def update(self, session: InventorySession, expected_version: int) -> None:
        """以 row_version 做樂觀鎖更新；避免兩個清點人員互相覆蓋。"""
        result = self._conn.execute(text(
            """UPDATE inventory_sessions SET status = :status, started_by = CAST(:started_by AS uuid),
                started_at = CAST(:started_at AS timestamptz), completed_by = CAST(:completed_by AS uuid),
                completed_at = CAST(:completed_at AS timestamptz), row_version = row_version + 1
                WHERE id = CAST(:id AS uuid) AND row_version = :expected_version"""
        ), {"id": session.id, "status": session.status, "started_by": session.started_by,
            "started_at": session.started_at, "completed_by": session.completed_by,
            "completed_at": session.completed_at, "expected_version": expected_version})
        if result.rowcount != 1:
            from ..domain import AggregateVersionConflict
            raise AggregateVersionConflict("inventory session 版本已變更")
        for item in session.items:
            self._conn.execute(text(
                """UPDATE inventory_items SET result = :result, observed_zone_id = CAST(:observed_zone_id AS uuid),
                    evidence_position_id = CAST(:evidence_position_id AS uuid), reviewed_by = CAST(:reviewed_by AS uuid),
                    reviewed_at = CAST(:reviewed_at AS timestamptz), note = :note
                    WHERE session_id = CAST(:session_id AS uuid) AND asset_id = CAST(:asset_id AS uuid)"""
            ), {"session_id": session.id, "asset_id": item.asset_id, "result": item.result,
                "observed_zone_id": item.observed_zone_id, "evidence_position_id": item.evidence_position_id,
                "reviewed_by": item.reviewed_by, "reviewed_at": item.reviewed_at, "note": item.note})
