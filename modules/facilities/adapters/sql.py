"""SiteRepository 的 SQLAlchemy 實作。

在「已由 apps/api-host/db.request_context 注入情境（SET LOCAL ROLE app_api + app.*）」的連線上查詢。
tenant 隔離交給 T03 FORCE RLS；site scope 以 0001 既有的 app.current_site_ids() 於 SQL 內過濾
（回 NULL＝租戶內全站，非空＝只見這些 site），不在此重寫情境、不採信任何呼叫端傳入的範圍。
"""
from __future__ import annotations

from typing import List, Optional

from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..domain import Site

_SELECT_COLS = "id, code, name, site_type, timezone, status"


class SqlSiteRepository:
    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def context_site_ids(self) -> Optional[List[str]]:
        raw = self._conn.execute(text("SELECT current_setting('app.site_ids', true)")).scalar()
        ids = [s for s in (raw or "").split(",") if s]
        return ids or None

    def list_sites(self) -> List[Site]:
        rows = self._conn.execute(text(
            "SELECT " + _SELECT_COLS + " FROM sites "
            "WHERE (app.current_site_ids() IS NULL OR id = ANY(app.current_site_ids())) "
            "ORDER BY code"
        )).fetchall()
        return [
            Site(id=str(r[0]), code=r[1], name=r[2], site_type=r[3], timezone=r[4], status=r[5])
            for r in rows
        ]
