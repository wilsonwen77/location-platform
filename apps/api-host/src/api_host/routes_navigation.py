from __future__ import annotations

from typing import Optional

from fastapi import Depends, Query, Request
from fastapi.responses import JSONResponse

from api_host import db, security
from modules.authorization.application import require_capability
from modules.authorization.adapters.sql import SqlCapabilityRepository
from modules.identity.application import VerifiedPrincipal
from modules.navigation import application as navigation_app
from modules.navigation.domain import NavigationError
from modules.facilities import domain as facilities_domain


def _problem(status: int, code: str, detail: str = "") -> JSONResponse:
    body = {"type": "about:blank", "title": code, "status": status,
            "code": code, "trace_id": security.new_trace_id()}
    if detail:
        body["detail"] = detail
    return JSONResponse(status_code=status, content=body, media_type="application/problem+json")


def register_navigation_routes(app, require_principal) -> None:
    @app.post("/v1/navigation/route")
    async def create_preview_route(
        request: Request,
        principal: VerifiedPrincipal = Depends(require_principal),
        site_id: Optional[str] = Query(default=None),
    ):
        if not isinstance(site_id, str) or not facilities_domain.is_uuid(site_id):
            return _problem(400, "NAVIGATION_INVALID_REQUEST", "site_id query 必填")
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return _problem(400, "NAVIGATION_INVALID_REQUEST", "request body 必須是 JSON")
        try:
            with db.request_context(app.state.engine, principal) as conn:
                require_capability(SqlCapabilityRepository(conn), principal_id=principal.user_id,
                                  capability_code="facilities.building.read", site_id=site_id)
                return navigation_app.plan_route(site_id=site_id, body=body)
        except NavigationError as exc:
            return _problem(422, exc.code, str(exc))
        except ValueError as exc:
            return _problem(400, "NAVIGATION_INVALID_REQUEST", str(exc))
