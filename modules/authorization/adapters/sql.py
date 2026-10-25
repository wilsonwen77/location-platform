"""PostgreSQL runtime capability resolver, protected by tenant RLS."""
from __future__ import annotations

from typing import Optional

from sqlalchemy import text
from sqlalchemy.engine import Connection


class SqlCapabilityRepository:
    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def has_capability(self, principal_id: str, capability_code: str,
                       site_id: Optional[str]) -> bool:
        value = self._conn.execute(
            text(
                "SELECT EXISTS ("
                " SELECT 1 FROM role_assignments ra"
                " JOIN tenant_roles tr ON tr.tenant_id = ra.tenant_id AND tr.id = ra.role_id"
                " JOIN role_capability_grants rcg"
                "   ON rcg.tenant_id = tr.tenant_id AND rcg.role_id = tr.id"
                " JOIN permission_capabilities pc ON pc.code = rcg.capability_code"
                " WHERE ra.principal_id = CAST(:principal_id AS uuid)"
                "   AND rcg.capability_code = :capability_code"
                "   AND ra.status = 'active' AND tr.status = 'active' AND pc.status = 'active'"
                "   AND ra.valid_from <= CURRENT_TIMESTAMP"
                "   AND (ra.valid_until IS NULL OR ra.valid_until > CURRENT_TIMESTAMP)"
                "   AND (ra.site_id IS NULL OR ra.site_id = CAST(:site_id AS uuid))"
                ")"
            ),
            {"principal_id": principal_id, "capability_code": capability_code,
             "site_id": site_id},
        ).scalar()
        return bool(value)
