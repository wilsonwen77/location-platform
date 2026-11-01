from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, Query, Request
from fastapi.responses import JSONResponse, Response

from api_host import db, security
from modules.handover import application as handover_app
from modules.handover.adapters.sql_read import SqlHandoverReadRepository
from modules.handover.adapters.sql_write import HandoverWriteContext, SqlHandoverWriteRepository
from modules.handover.domain import (ValidationError, is_uuid, AggregateVersionConflict, cancel_handover,
                                     ActorContext, HandoverDiscrepancyUnresolved, HandoverNotRecipient,
                                     HandoverAlreadyFinal, InvalidTransition, HumanConfirmationRequired, reject_handover)
from modules.identity.application import VerifiedPrincipal
from modules.authorization.application import require_capability
from modules.authorization.adapters.sql import SqlCapabilityRepository
from modules.authorization import domain as authorization_domain
from modules.integration.csv_export import serialize_rows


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
                require_capability(SqlCapabilityRepository(conn), principal_id=principal.user_id,
                                   capability_code="handover.record.manage", site_id=site_id)
                SqlHandoverWriteRepository(conn, HandoverWriteContext(site_id)).save(handover)
            return handover_app.handover_contract(handover)
        except authorization_domain.PermissionDenied:
            return _problem(403, "PERMISSION_DENIED")
        except ValidationError as exc:
            return _problem(400, "VALIDATION_FAILED", str(exc))
        except ValueError as exc:
            return _problem(400, "VALIDATION_FAILED", str(exc))

    @app.get("/v1/handovers/{handover_id}")
    def get_handover(handover_id: str, principal: VerifiedPrincipal = Depends(require_principal),
                     site_id: Optional[str] = Query(default=None)):
        if app.state.engine is None:
            return _problem(503, "HANDOVER_STORAGE_UNAVAILABLE", "資料庫尚未設定")
        if not is_uuid(handover_id) or not is_uuid(site_id):
            return _problem(400, "VALIDATION_FAILED", "handover_id 與 site_id 必須是 UUID")
        with db.request_context(app.state.engine, principal) as conn:
            try:
                require_capability(SqlCapabilityRepository(conn), principal_id=principal.user_id,
                                   capability_code="handover.record.manage", site_id=site_id)
            except authorization_domain.PermissionDenied:
                return _problem(403, "PERMISSION_DENIED")
            handover = SqlHandoverReadRepository(conn).get(handover_id)
        return _problem(404, "HANDOVER_NOT_FOUND") if handover is None else handover_app.handover_contract(handover)

    @app.get("/v1/handovers/{handover_id}/export.csv")
    def export_handover_csv(handover_id: str, principal: VerifiedPrincipal = Depends(require_principal),
                            site_id: Optional[str] = Query(default=None)):
        if app.state.engine is None: return _problem(503, "HANDOVER_STORAGE_UNAVAILABLE", "資料庫尚未設定")
        if not is_uuid(handover_id) or not is_uuid(site_id): return _problem(400, "VALIDATION_FAILED", "handover_id 與 site_id 必須是 UUID")
        try:
            with db.request_context(app.state.engine, principal) as conn:
                require_capability(SqlCapabilityRepository(conn), principal_id=principal.user_id, capability_code="handover.record.manage", site_id=site_id)
                handover = SqlHandoverReadRepository(conn).get(handover_id)
            if handover is None: return _problem(404, "HANDOVER_NOT_FOUND")
            rows = [{"handover_id": handover.id, "code": handover.code, "status": handover.status, "asset_id": item.asset_id,
                     "condition_from": item.condition_from, "condition_to": item.condition_to, "discrepancy_note": item.discrepancy_note} for item in handover.items]
            return Response(serialize_rows(rows, ("handover_id", "code", "status", "asset_id", "condition_from", "condition_to", "discrepancy_note")), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="handover-{handover.code}.csv"'})
        except authorization_domain.PermissionDenied: return _problem(403, "PERMISSION_DENIED")

    @app.post("/v1/handovers/{handover_id}/cancel")
    def cancel_handover_route(
        handover_id: str, request: Request, principal: VerifiedPrincipal = Depends(require_principal),
        site_id: Optional[str] = Query(default=None),
    ):
        if app.state.engine is None:
            return _problem(503, "HANDOVER_STORAGE_UNAVAILABLE", "資料庫尚未設定")
        if not is_uuid(handover_id) or not is_uuid(site_id):
            return _problem(400, "VALIDATION_FAILED", "handover_id 與 site_id 必須是 UUID")
        expected = request.headers.get("If-Match")
        if expected is None or not expected.isdigit():
            return _problem(428, "AGGREGATE_VERSION_CONFLICT", "需要 If-Match 版本號")
        try:
            with db.request_context(app.state.engine, principal) as conn:
                require_capability(SqlCapabilityRepository(conn), principal_id=principal.user_id,
                                   capability_code="handover.record.manage", site_id=site_id)
                repo = SqlHandoverReadRepository(conn)
                current = repo.get(handover_id)
                if current is None:
                    return _problem(404, "HANDOVER_NOT_FOUND")
                if current.row_version != int(expected):
                    return _problem(428, "AGGREGATE_VERSION_CONFLICT")
                updated = cancel_handover(current, datetime.now(timezone.utc).isoformat(), int(expected))
                SqlHandoverWriteRepository(conn, HandoverWriteContext(site_id)).update(updated, int(expected))
                return handover_app.handover_contract(updated)
        except authorization_domain.PermissionDenied:
            return _problem(403, "PERMISSION_DENIED")
        except AggregateVersionConflict:
            return _problem(428, "AGGREGATE_VERSION_CONFLICT")

    @app.post("/v1/handovers/{handover_id}/submit")
    async def submit_handover_route(
        handover_id: str, request: Request, principal: VerifiedPrincipal = Depends(require_principal),
        site_id: Optional[str] = Query(default=None),
    ):
        if app.state.engine is None:
            return _problem(503, "HANDOVER_STORAGE_UNAVAILABLE", "資料庫尚未設定")
        if not is_uuid(handover_id) or not is_uuid(site_id):
            return _problem(400, "VALIDATION_FAILED", "handover_id 與 site_id 必須是 UUID")
        try:
            args = handover_app.parse_submit_request(await request.json())
            with db.request_context(app.state.engine, principal) as conn:
                require_capability(SqlCapabilityRepository(conn), principal_id=principal.user_id,
                                   capability_code="handover.record.execute", site_id=site_id)
                current = SqlHandoverReadRepository(conn).get(handover_id)
                if current is None:
                    return _problem(404, "HANDOVER_NOT_FOUND")
                updated = handover_app.submit_shift_handover(current, **args)
                SqlHandoverWriteRepository(conn, HandoverWriteContext(site_id)).update(updated, current.row_version)
                return handover_app.handover_contract(updated)
        except authorization_domain.PermissionDenied:
            return _problem(403, "PERMISSION_DENIED")
        except AggregateVersionConflict:
            return _problem(428, "AGGREGATE_VERSION_CONFLICT")
        except (ValidationError, ValueError) as exc:
            return _problem(400, "VALIDATION_FAILED", str(exc))
        except (InvalidTransition, HandoverAlreadyFinal) as exc:
            return _problem(409, "HANDOVER_INVALID_TRANSITION", str(exc))

    @app.post("/v1/handovers/{handover_id}/accept")
    async def accept_handover_route(
        handover_id: str, request: Request, principal: VerifiedPrincipal = Depends(require_principal),
        site_id: Optional[str] = Query(default=None),
    ):
        if app.state.engine is None:
            return _problem(503, "HANDOVER_STORAGE_UNAVAILABLE", "資料庫尚未設定")
        if not is_uuid(handover_id) or not is_uuid(site_id):
            return _problem(400, "VALIDATION_FAILED", "handover_id 與 site_id 必須是 UUID")
        try:
            args = handover_app.parse_accept_request(await request.json())
            with db.request_context(app.state.engine, principal) as conn:
                require_capability(SqlCapabilityRepository(conn), principal_id=principal.user_id,
                                   capability_code="handover.record.execute", site_id=site_id)
                current = SqlHandoverReadRepository(conn).get(handover_id)
                if current is None:
                    return _problem(404, "HANDOVER_NOT_FOUND")
                actor = ActorContext(principal.user_id, "human", True)
                updated = handover_app.accept_shift_handover(current, actor=actor, **args)
                SqlHandoverWriteRepository(conn, HandoverWriteContext(site_id)).update(updated, current.row_version)
                return handover_app.handover_contract(updated)
        except authorization_domain.PermissionDenied:
            return _problem(403, "PERMISSION_DENIED")
        except AggregateVersionConflict:
            return _problem(428, "AGGREGATE_VERSION_CONFLICT")
        except HandoverNotRecipient as exc:
            return _problem(403, "HANDOVER_NOT_RECIPIENT", str(exc))
        except (HandoverDiscrepancyUnresolved, HumanConfirmationRequired) as exc:
            return _problem(409, "HANDOVER_DISCREPANCY_UNRESOLVED", str(exc))
        except (ValidationError, ValueError) as exc:
            return _problem(400, "VALIDATION_FAILED", str(exc))
        except (InvalidTransition, HandoverAlreadyFinal) as exc:
            return _problem(409, "HANDOVER_INVALID_TRANSITION", str(exc))

    @app.post("/v1/handovers/{handover_id}/reject")
    async def reject_handover_route(handover_id: str, request: Request, principal: VerifiedPrincipal = Depends(require_principal),
                                    site_id: Optional[str] = Query(default=None)):
        if app.state.engine is None:
            return _problem(503, "HANDOVER_STORAGE_UNAVAILABLE", "資料庫尚未設定")
        if not is_uuid(handover_id) or not is_uuid(site_id):
            return _problem(400, "VALIDATION_FAILED", "handover_id 與 site_id 必須是 UUID")
        try:
            args = handover_app.parse_reject_request(await request.json())
            with db.request_context(app.state.engine, principal) as conn:
                require_capability(SqlCapabilityRepository(conn), principal_id=principal.user_id,
                                   capability_code="handover.record.execute", site_id=site_id)
                current = SqlHandoverReadRepository(conn).get(handover_id)
                if current is None: return _problem(404, "HANDOVER_NOT_FOUND")
                updated = reject_handover(current, ActorContext(principal.user_id, "human", True), **args)
                SqlHandoverWriteRepository(conn, HandoverWriteContext(site_id)).update(updated, current.row_version)
                return handover_app.handover_contract(updated)
        except authorization_domain.PermissionDenied: return _problem(403, "PERMISSION_DENIED")
        except AggregateVersionConflict: return _problem(428, "AGGREGATE_VERSION_CONFLICT")
        except HandoverNotRecipient as exc: return _problem(403, "HANDOVER_NOT_RECIPIENT", str(exc))
        except HumanConfirmationRequired as exc: return _problem(409, "HUMAN_CONFIRMATION_REQUIRED", str(exc))
        except (ValidationError, ValueError) as exc: return _problem(400, "VALIDATION_FAILED", str(exc))
        except (InvalidTransition, HandoverAlreadyFinal) as exc: return _problem(409, "HANDOVER_INVALID_TRANSITION", str(exc))
