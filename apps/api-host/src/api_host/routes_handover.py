from __future__ import annotations

from typing import Optional

from fastapi import Depends, Query, Request
from fastapi.responses import JSONResponse

from api_host import db, security
from modules.handover import application as handover_app
from modules.handover.adapters.sql_read import SqlHandoverReadRepository
from modules.handover.adapters.sql_write import HandoverWriteContext, SqlHandoverWriteRepository
from modules.handover.domain import ValidationError, is_uuid
from modules.identity.application import VerifiedPrincipal


def _problem(status: int, code: str, detail: str = "") -> JSONResponse:
    body = {"type": "about:blank", "title": code, "status": status,
            "code": code, "trace_id": security.new_trace_id()}
    if detail:
        body["detail"] = detail
    return JSONResponse(status_code=status, content=body, media_type="application/problem+json")


def register_handover_routes(app, require_principal) -> None:
    @app.post("/v1/handovers")
    async def create_handover(
        request: Request, principal: VerifiedPrincipal = Depends(require_principal),
        site_id: Optional[str] = Query(default=None),
    ):
        if app.state.engine is None:
            return _problem(503, "HANDOVER_STORAGE_UNAVAILABLE", "資料庫尚未設定")
        if not isinstance(site_id, str) or not is_uuid(site_id):
            return _problem(400, "VALIDATION_FAILED", "site_id query 必填且必須是 UUID")
        try:
            body = await request.json()
            args = handover_app.parse_handover_request(body)
            handover = handover_app.create_shift_handover(**args)
            with db.request_context(app.state.engine, principal) as conn:
                SqlHandoverWriteRepository(conn, HandoverWriteContext(site_id)).save(handover)
            return handover_app.handover_contract(handover)
        except ValidationError as exc:
            return _problem(400, "VALIDATION_FAILED", str(exc))
        except ValueError as exc:
            return _problem(400, "VALIDATION_FAILED", str(exc))

    @app.get("/v1/handovers/{handover_id}")
    def get_handover(handover_id: str, principal: VerifiedPrincipal = Depends(require_principal)):
        if app.state.engine is None:
            return _problem(503, "HANDOVER_STORAGE_UNAVAILABLE", "資料庫尚未設定")
        if not is_uuid(handover_id):
            return _problem(400, "VALIDATION_FAILED", "handover_id 必須是 UUID")
        with db.request_context(app.state.engine, principal) as conn:
            handover = SqlHandoverReadRepository(conn).get(handover_id)
        return _problem(404, "HANDOVER_NOT_FOUND") if handover is None else handover_app.handover_contract(handover)
