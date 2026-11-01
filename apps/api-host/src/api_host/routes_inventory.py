from __future__ import annotations

from typing import Optional

from fastapi import Depends, Query, Request
from fastapi.responses import JSONResponse, Response

from api_host import db, security
from modules.identity.application import VerifiedPrincipal
from modules.inventory import application as inventory_app
from modules.inventory.adapters.sql_read import SqlInventoryReadRepository
from modules.inventory.adapters.sql_write import InventoryWriteContext, SqlInventoryWriteRepository
from modules.inventory.domain import (ValidationError, is_uuid, ActorContext, PositionSnapshot,
                                      start_inventory_session, classify_session_item,
                                      review_session_item, complete_inventory_session, to_review,
                                      InventoryAlreadyRunning, InventoryItemsPending, InvalidTransition,
                                      HumanConfirmationRequired, AggregateVersionConflict,
                                      cancel_inventory_session)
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

    @app.get("/v1/inventory/sessions/{session_id}/export.csv")
    def export_inventory_csv(session_id: str, principal: VerifiedPrincipal = Depends(require_principal),
                             site_id: Optional[str] = Query(default=None)):
        if app.state.engine is None: return _problem(503, "INVENTORY_STORAGE_UNAVAILABLE", "資料庫尚未設定")
        if not is_uuid(session_id) or not is_uuid(site_id): return _problem(400, "VALIDATION_FAILED", "session_id 與 site_id 必須是 UUID")
        try:
            with db.request_context(app.state.engine, principal) as conn:
                require_capability(SqlCapabilityRepository(conn), principal_id=principal.user_id, capability_code="inventory.session.manage", site_id=site_id)
                session = SqlInventoryReadRepository(conn).get(session_id)
            if session is None: return _problem(404, "INVENTORY_SESSION_NOT_FOUND")
            rows = [{"session_id": session.id, "code": session.code, "status": session.status, "asset_id": item.asset_id,
                     "result": item.result, "expected_zone_id": item.expected_zone_id, "observed_zone_id": item.observed_zone_id, "note": item.note} for item in session.items]
            return Response(serialize_rows(rows, ("session_id", "code", "status", "asset_id", "result", "expected_zone_id", "observed_zone_id", "note")), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="inventory-{session.code}.csv"'})
        except authorization_domain.PermissionDenied: return _problem(403, "PERMISSION_DENIED")

    def _load(conn, session_id: str):
        return SqlInventoryReadRepository(conn).get(session_id)

    def _actor(principal: VerifiedPrincipal) -> ActorContext:
        return ActorContext(principal.user_id, "human", True)

    @app.post("/v1/inventory/sessions/{session_id}/start")
    async def start_inventory(session_id: str, request: Request, principal: VerifiedPrincipal = Depends(require_principal),
                              site_id: Optional[str] = Query(default=None)):
        return await _inventory_transition(app, request, principal, session_id, site_id, "execute", "start")

    @app.post("/v1/inventory/sessions/{session_id}/review")
    async def move_inventory_review(session_id: str, request: Request, principal: VerifiedPrincipal = Depends(require_principal),
                                    site_id: Optional[str] = Query(default=None)):
        return await _inventory_transition(app, request, principal, session_id, site_id, "manage", "review")

    @app.post("/v1/inventory/sessions/{session_id}/complete")
    async def complete_inventory(session_id: str, request: Request, principal: VerifiedPrincipal = Depends(require_principal),
                                 site_id: Optional[str] = Query(default=None)):
        return await _inventory_transition(app, request, principal, session_id, site_id, "manage", "complete")

    @app.post("/v1/inventory/sessions/{session_id}/cancel")
    def cancel_inventory(session_id: str, request: Request, principal: VerifiedPrincipal = Depends(require_principal),
                         site_id: Optional[str] = Query(default=None)):
        if app.state.engine is None:
            return _problem(503, "INVENTORY_STORAGE_UNAVAILABLE", "資料庫尚未設定")
        if not is_uuid(session_id) or not is_uuid(site_id):
            return _problem(400, "VALIDATION_FAILED", "session_id 與 site_id 必須是 UUID")
        expected = request.headers.get("If-Match")
        if expected is None or not expected.isdigit():
            return _problem(428, "AGGREGATE_VERSION_CONFLICT", "需要 If-Match 版本號")
        try:
            with db.request_context(app.state.engine, principal) as conn:
                require_capability(SqlCapabilityRepository(conn), principal_id=principal.user_id,
                                   capability_code="inventory.session.manage", site_id=site_id)
                current = SqlInventoryReadRepository(conn).get(session_id)
                if current is None: return _problem(404, "INVENTORY_SESSION_NOT_FOUND")
                updated = cancel_inventory_session(current)
                SqlInventoryWriteRepository(conn, InventoryWriteContext(site_id, principal.user_id)).update(updated, int(expected))
                return inventory_app.session_contract(updated)
        except authorization_domain.PermissionDenied: return _problem(403, "PERMISSION_DENIED")
        except AggregateVersionConflict: return _problem(428, "AGGREGATE_VERSION_CONFLICT")
        except (InvalidTransition, ValidationError, ValueError) as exc: return _problem(409, "INVENTORY_INVALID_TRANSITION", str(exc))

    @app.post("/v1/inventory/sessions/{session_id}/items/{asset_id}/classify")
    async def classify_inventory(session_id: str, asset_id: str, request: Request,
                                 principal: VerifiedPrincipal = Depends(require_principal),
                                 site_id: Optional[str] = Query(default=None)):
        return await _inventory_item_action(app, request, principal, session_id, asset_id, site_id, "classify")

    @app.post("/v1/inventory/sessions/{session_id}/items/{asset_id}/review")
    async def review_inventory(session_id: str, asset_id: str, request: Request,
                               principal: VerifiedPrincipal = Depends(require_principal),
                               site_id: Optional[str] = Query(default=None)):
        return await _inventory_item_action(app, request, principal, session_id, asset_id, site_id, "review")


async def _inventory_transition(app, request, principal, session_id, site_id, capability, action):
    if app.state.engine is None or not is_uuid(session_id) or not is_uuid(site_id):
        return _problem(503 if app.state.engine is None else 400, "INVENTORY_STORAGE_UNAVAILABLE" if app.state.engine is None else "VALIDATION_FAILED")
    try:
        body = await request.json()
        timestamp = body.get("at") if isinstance(body, dict) else None
        expected = request.headers.get("If-Match")
        if expected is None or not expected.isdigit():
            return _problem(428, "AGGREGATE_VERSION_CONFLICT", "需要 If-Match 版本號")
        with db.request_context(app.state.engine, principal) as conn:
            require_capability(SqlCapabilityRepository(conn), principal_id=principal.user_id,
                               capability_code="inventory.session.%s" % capability, site_id=site_id)
            current = SqlInventoryReadRepository(conn).get(session_id)
            if current is None: return _problem(404, "INVENTORY_SESSION_NOT_FOUND")
            if action == "start": updated = start_inventory_session(current, ActorContext(principal.user_id, "human", True), timestamp)
            elif action == "review": updated = to_review(current)
            else: updated = complete_inventory_session(current, ActorContext(principal.user_id, "human", True), timestamp)
            SqlInventoryWriteRepository(conn, InventoryWriteContext(site_id, principal.user_id)).update(updated, int(expected))
            return inventory_app.session_contract(updated)
    except authorization_domain.PermissionDenied: return _problem(403, "PERMISSION_DENIED")
    except (ValidationError, ValueError) as exc: return _problem(400, "VALIDATION_FAILED", str(exc))
    except (InventoryAlreadyRunning, InventoryItemsPending, InvalidTransition, HumanConfirmationRequired) as exc:
        return _problem(409, "INVENTORY_INVALID_TRANSITION", str(exc))


async def _inventory_item_action(app, request, principal, session_id, asset_id, site_id, action):
    if app.state.engine is None or not is_uuid(session_id) or not is_uuid(asset_id) or not is_uuid(site_id):
        return _problem(503 if app.state.engine is None else 400, "INVENTORY_STORAGE_UNAVAILABLE" if app.state.engine is None else "VALIDATION_FAILED")
    try:
        body = await request.json()
        expected = request.headers.get("If-Match")
        if expected is None or not expected.isdigit():
            return _problem(428, "AGGREGATE_VERSION_CONFLICT", "需要 If-Match 版本號")
        with db.request_context(app.state.engine, principal) as conn:
            capability = "inventory.session.execute" if action == "classify" else "inventory.discrepancy.review"
            require_capability(SqlCapabilityRepository(conn), principal_id=principal.user_id,
                               capability_code=capability, site_id=site_id)
            current = SqlInventoryReadRepository(conn).get(session_id)
            if current is None: return _problem(404, "INVENTORY_SESSION_NOT_FOUND")
            if action == "classify":
                raw = body.get("position") if isinstance(body, dict) else None
                position = None if raw is None else PositionSnapshot(raw.get("zone_id"), raw.get("quality_score"), raw.get("age_sec"), raw.get("position_id"), raw.get("observed_at"))
                updated = classify_session_item(current, asset_id, position, min_quality=body.get("min_quality", 50), stale_after_sec=body.get("stale_after_sec", 300))
            else:
                updated = review_session_item(current, asset_id, body.get("new_result"), ActorContext(principal.user_id, "human", True), body.get("note"), body.get("reviewed_at"))
            SqlInventoryWriteRepository(conn, InventoryWriteContext(site_id, principal.user_id)).update(updated, int(expected))
            return inventory_app.session_contract(updated)
    except authorization_domain.PermissionDenied: return _problem(403, "PERMISSION_DENIED")
    except (ValidationError, ValueError) as exc: return _problem(400, "VALIDATION_FAILED", str(exc))
    except (InvalidTransition, HumanConfirmationRequired) as exc: return _problem(409, "INVENTORY_INVALID_TRANSITION", str(exc))
