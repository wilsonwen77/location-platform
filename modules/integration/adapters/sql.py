"""FHIR egress consent 的 SQLAlchemy 真機 adapter（PLATFORM-FHIR-EGRESS-GATEWAY）。

在「已由 api-host/db.request_context 注入情境（SET LOCAL ROLE app_api + app.*）」的連線上執行。
只讀 fhir_egress_consent（0023）；tenant 由 RLS 情境決定、不採信 body。fail-closed：無 active 列＝未同意。
"""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Connection


class SqlEgressConsentStore:
    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def egress_consent_active(self, scope: str = "safety_flag") -> bool:
        """當前租戶（RLS）對該 scope 是否有 active 同意；查無/active=false → False（fail-closed）。"""
        if not isinstance(scope, str) or scope == "":
            return False
        row = self._conn.execute(
            text("SELECT 1 FROM fhir_egress_consent WHERE scope = :s AND active = true"),
            {"s": scope},
        ).first()
        return row is not None
