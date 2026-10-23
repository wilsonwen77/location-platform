"""PLATFORM-T08C 定位查詢路由：GET /v1/positions/latest（listLatestPositions）。

對外實作 T02 已凍結契約：回視野內各 asset 最新位置估算（is_latest）。沿用 db.request_context 的 per-request
情境（SET LOCAL ROLE app_api + app.* → FORCE RLS），把連線包成 SqlPositionStore 交給 positioning 讀取。

查詢：site_id（必填 UUID）、updated_after（tz-aware date-time，選）、include_simulated（bool，預設 false）。
site 不在情境→403 TENANT_SCOPE_DENIED（契約 Forbidden）；其餘租戶隔離由 0011 FORCE RLS 保證。
回 200 {items:[PositionEstimate], server_time}。401 由 require_principal/AuthError。

註：位置估算之『寫入＋is_latest 單一交易切換』為 server 端 compute/worker 路徑（SqlPositionStore.persist_estimate_and_promote），
非對外 HTTP 端點（契約 /v1/positions/latest 僅 GET）；承重於 verify_positioning_http_db 直呼 adapter 驗證。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict

from fastapi import Depends, Request
from fastapi.responses import JSONResponse

from api_host import db, security
from modules.identity.application import VerifiedPrincipal
from modules.positioning import api as pos_api
from modules.positioning.adapters.sql import SqlPositionStore
from modules.positioning.domain import ValidationError


def _problem(status: int, code: str, detail: str = "") -> JSONResponse:
    body: Dict[str, Any] = {
        "type": "about:blank", "title": code, "status": status,
        "code": code, "trace_id": security.new_trace_id(),
    }
    if detail:
        body["detail"] = detail
    return JSONResponse(status_code=status, content=body, media_type="application/problem+json")


def register_position_routes(app, require_principal) -> None:

    @app.get("/v1/positions/latest")
    def list_latest_positions(request: Request,
                              principal: VerifiedPrincipal = Depends(require_principal)):
        if app.state.engine is None:
            return _problem(503, "CONFIG_MISSING", "engine 未設定")
        try:
            site_id, updated_after, include_simulated = pos_api.validate_latest_query(
                request.query_params.get("site_id"),
                request.query_params.get("updated_after"),
                request.query_params.get("include_simulated"),
            )
        except ValidationError as exc:
            return _problem(400, pos_api.HTTP_VALIDATION_FAILED, str(exc))
        with db.request_context(app.state.engine, principal) as conn:
            store = SqlPositionStore(conn)
            if not store.site_in_scope(site_id):
                return _problem(403, pos_api.HTTP_SCOPE_DENIED, "site 不在當前情境")
            items = store.latest_positions(site_id, updated_after, include_simulated)
        server_time = datetime.now(timezone.utc).isoformat()
        return pos_api.latest_response(items, server_time)
