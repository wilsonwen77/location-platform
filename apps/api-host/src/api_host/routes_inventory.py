from __future__ import annotations

from typing import Optional

from fastapi import Depends, Query, Request
from fastapi.responses import JSONResponse

from api_host import db, security
from modules.identity.application import VerifiedPrincipal
from modules.inventory import application as inventory_app
from modules.inventory.adapters.sql_read import SqlInventoryReadRepository
from modules.inventory.adapters.sql_write import InventoryWriteContext, SqlInventoryWriteRepository
from modules.inventory.domain import ValidationError, is_uuid
from modules.authorization.application import require_capability
from modules.authorization.adapters.sql import SqlCapabilityRepository
from modules.authorization import domain as authorization_domain


def _problem(status: int, code: str, detail: str = "") -> JSONResponse:
    body = {"type": "about:blank", "title": code, "status": status,
            "code": code, "trace_id": security.new_trace_id()}
    if detail:
        body["detail"] = detail
    return JSONResponse(status_code=status, content=body, media_type="application/problem+json")


def register_inventory_routes(app, require_principal) -> None:
    @app.post("/v1/inventory/sessions")
    async def create_inventory_session(
        request: Request, principal: VerifiedPrincipal = Depends(require_principal),
        site_id: Optional[str] = Query(default=None),
    ):
        if app.state.engine is None:
            return _problem(503, "INVENTORY_STORAGE_UNAVAILABLE", "資料庫尚未設定")
        if not isinstance(site_id, str) or not is_uuid(site_id):
            return _problem(400, "VALIDATION_FAILED", "site_id query 必填且必須是 UUID")
        try:
            body = await request.json()
            args = inventory_app.parse_count_request(body)
            session = inventory_app.start_count(**args)
            with db.request_context(app.state.engine, principal) as conn:
                require_capability(SqlCapabilityRepository(conn), principal_id=principal.user_id,
                                   capability_code="inventory.session.manage", site_id=site_id)
                SqlInventoryWriteRepository(conn, InventoryWriteContext(site_id, principal.user_id)).save(session)
            return inventory_app.session_contract(session)
        except authorization_domain.PermissionDenied:
            return _problem(403, "PERMISSION_DENIED")
        except ValidationError as exc:
            return _problem(400, "VALIDATION_FAILED", str(exc))
        except ValueError as exc:
            return _problem(400, "VALIDATION_FAILED", str(exc))

    @app.get("/v1/inventory/sessions/{session_id}")
    def get_inventory_session(session_id: str, principal: VerifiedPrincipal = Depends(require_principal),
                             site_id: Optional[str] = Query(default=None)):
        if app.state.engine is None:
            return _problem(503, "INVENTORY_STORAGE_UNAVAILABLE", "資料庫尚未設定")
        if not is_uuid(session_id) or not is_uuid(site_id):
            return _problem(400, "VALIDATION_FAILED", "session_id 與 site_id 必須是 UUID")
        with db.request_context(app.state.engine, principal) as conn:
            try:
                require_capability(SqlCapabilityRepository(conn), principal_id=principal.user_id,
                                   capability_code="inventory.session.manage", site_id=site_id)
            except authorization_domain.PermissionDenied:
                return _problem(403, "PERMISSION_DENIED")
            session = SqlInventoryReadRepository(conn).get(session_id)
        return _problem(404, "INVENTORY_SESSION_NOT_FOUND") if session is None else inventory_app.session_contract(session)
