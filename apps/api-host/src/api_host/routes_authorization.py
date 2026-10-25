"""角色範本、角色修訂、四眼核准、啟用與指派 HTTP 路由。"""
from __future__ import annotations

from typing import Optional

from fastapi import Depends, Query, Request
from fastapi.responses import JSONResponse

from api_host import db, security
from modules.authorization import domain as auth_domain
from modules.authorization import role_application as roles
from modules.authorization import role_domain
from modules.authorization.adapters.role_sql import SqlRoleRepository
from modules.identity.application import VerifiedPrincipal


def _problem(status: int, code: str, detail: str = "") -> JSONResponse:
    body = {"type": "about:blank", "title": code, "status": status,
            "code": code, "trace_id": security.new_trace_id()}
    if detail:
        body["detail"] = detail
    return JSONResponse(status_code=status, content=body,
                        media_type="application/problem+json")


def _map(exc: Exception) -> JSONResponse | None:
    if isinstance(exc, (auth_domain.PermissionDenied, role_domain.PermissionDenied,
                        role_domain.ScopeDenied, role_domain.SeparationOfDutyViolation)):
        return _problem(403, "PERMISSION_DENIED")
    if isinstance(exc, role_domain.RevisionNotFound):
        return _problem(404, "NOT_FOUND")
    if isinstance(exc, role_domain.ContentHashMismatch):
        return _problem(409, "APPROVAL_STALE")
    if isinstance(exc, role_domain.IdempotencyConflict):
        return _problem(409, "IDEMPOTENCY_PAYLOAD_MISMATCH")
    if isinstance(exc, role_domain.VersionConflict):
        return _problem(409, "AGGREGATE_VERSION_CONFLICT")
    if isinstance(exc, role_domain.InvalidTransition):
        return _problem(409, "ROLE_TRANSITION_INVALID", str(exc))
    if isinstance(exc, (role_domain.ValidationError, auth_domain.ValidationError)):
        return _problem(400, "VALIDATION_FAILED", str(exc))
    return None


def register_authorization_routes(app, require_principal) -> None:
    @app.get("/v1/admin/role-templates")
    def list_role_templates(
        site_id: Optional[str] = Query(default=None),
        principal: VerifiedPrincipal = Depends(require_principal),
    ):
        try:
            with db.request_context(app.state.engine, principal) as conn:
                return roles.list_templates(SqlRoleRepository(conn),
                                            principal_id=principal.user_id, site_id=site_id)
        except Exception as exc:  # noqa: BLE001
            mapped = _map(exc)
            if mapped is None:
                raise
            return mapped
    @app.post("/v1/admin/tenant-roles", status_code=201)
    async def create_tenant_role(
        request: Request,
        principal: VerifiedPrincipal = Depends(require_principal),
    ):
        try:
            body = await request.json()
            with db.request_context(app.state.engine, principal) as conn:
                return roles.create_revision(
                    SqlRoleRepository(conn), principal_id=principal.user_id,
                    current_tenant_id=principal.tenant_id, body=body,
                    idempotency_key=request.headers.get("Idempotency-Key"))
        except Exception as exc:  # noqa: BLE001
            mapped = _map(exc)
            if mapped is None:
                raise
            return mapped

    @app.post("/v1/admin/tenant-roles/{revision_id}:preview")
    def preview_tenant_role(
        revision_id: str,
        principal: VerifiedPrincipal = Depends(require_principal),
    ):
        try:
            with db.request_context(app.state.engine, principal) as conn:
                return roles.preview_revision(SqlRoleRepository(conn),
                                              principal_id=principal.user_id,
                                              revision_id=revision_id)
        except Exception as exc:  # noqa: BLE001
            mapped = _map(exc)
            if mapped is None:
                raise
            return mapped

    @app.post("/v1/admin/tenant-roles/{revision_id}:approve")
    async def approve_tenant_role(
        revision_id: str, request: Request,
        principal: VerifiedPrincipal = Depends(require_principal),
    ):
        try:
            body = await request.json()
            if body.get("decision") != "approve":
                raise role_domain.ValidationError("本端點只接受 decision=approve")
            with db.request_context(app.state.engine, principal) as conn:
                return roles.approve_revision(
                    SqlRoleRepository(conn), principal_id=principal.user_id,
                    revision_id=revision_id, content_hash=body.get("content_hash"),
                    reason=body.get("reason"))
        except Exception as exc:  # noqa: BLE001
            mapped = _map(exc)
            if mapped is None:
                raise
            return mapped

    @app.post("/v1/admin/tenant-roles/{revision_id}:activate")
    def activate_tenant_role(
        revision_id: str, request: Request,
        principal: VerifiedPrincipal = Depends(require_principal),
    ):
        try:
            with db.request_context(app.state.engine, principal) as conn:
                return roles.activate_revision(
                    SqlRoleRepository(conn), principal_id=principal.user_id,
                    revision_id=revision_id, if_match=request.headers.get("If-Match"))
        except Exception as exc:  # noqa: BLE001
            mapped = _map(exc)
            if mapped is None:
                raise
            return mapped

    @app.post("/v1/admin/role-assignments", status_code=201)
    async def assign_role(
        request: Request,
        principal: VerifiedPrincipal = Depends(require_principal),
    ):
        try:
            body = await request.json()
            with db.request_context(app.state.engine, principal) as conn:
                return roles.assign_role(
                    SqlRoleRepository(conn), principal_id=principal.user_id,
                    current_tenant_id=principal.tenant_id, body=body,
                    idempotency_key=request.headers.get("Idempotency-Key"))
        except Exception as exc:  # noqa: BLE001
            mapped = _map(exc)
            if mapped is None:
                raise
            return mapped

    @app.post("/v1/admin/role-assignments/{assignment_id}:revoke")
    async def revoke_role(
        assignment_id: str, request: Request,
        principal: VerifiedPrincipal = Depends(require_principal),
    ):
        try:
            body = await request.json()
            with db.request_context(app.state.engine, principal) as conn:
                return roles.revoke_assignment(
                    SqlRoleRepository(conn), principal_id=principal.user_id,
                    assignment_id=assignment_id, reason=body.get("reason"))
        except Exception as exc:  # noqa: BLE001
            mapped = _map(exc)
            if mapped is None:
                raise
            return mapped
