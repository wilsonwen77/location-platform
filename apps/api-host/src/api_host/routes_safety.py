"""PLATFORM-T09B slice 2/3 安全事件垂直切片路由：
- POST /v1/sos-events（createSosEvent）：建立一筆 open SOS 事件，回 201 SosServerReceipt。
- GET  /v1/safety-events（listSafetyEvents）：列出當前情境事件，回 200 {items,next_cursor}。
- GET  /v1/safety-events/{eventId}（getSafetyEvent）：單一事件詳情，回 200 SafetyEventDetail。
- POST /v1/safety-events/{eventId}:acknowledge|start-response|confirm：具權限真人處理流程。
  :resolve 已停用（回 403 SAFETY_RESOLVE_NOT_ENABLED；Wilson 2026-10-27 D-resolve=A 紅線、不進不可逆終態、待 Wilson 另定）。
- GET  /console/safety（dev-only 同源）：純 fetch 的最小操作台（建立 SOS＋列表＋詳情）。

對外實作 packages/contracts/openapi/safety.yaml 已凍結契約（本 slice 不改契約/generated）。沿 db.request_context 的
per-request 情境（SET LOCAL ROLE app_api + app.* → FORCE RLS），把連線包成 SqlSafetyStore。
device/site 不在情境→403；engine 未設→503；無 token→401（require_principal/AuthError）。

🔴 紅線：不寫 sos_transmissions（對外發送）、不寫/執行 safety_escalation_steps（通知真人）。
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict

from fastapi import Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse

from api_host import db, security
from modules.identity.application import VerifiedPrincipal
from modules.safety import api as safety_api
from modules.safety.adapters.sql import SqlSafetyStore
from modules.safety.application import (
    apply_safety_event_action,
    create_sos_event,
    get_safety_event,
    list_safety_events,
)
from modules.safety.domain import ValidationError, is_uuid

_STATIC_DIR = Path(__file__).resolve().parent / "static"


def _problem(status: int, code: str, detail: str = "") -> JSONResponse:
    body: Dict[str, Any] = {
        "type": "about:blank", "title": code, "status": status,
        "code": code, "trace_id": security.new_trace_id(),
    }
    if detail:
        body["detail"] = detail
    return JSONResponse(status_code=status, content=body, media_type="application/problem+json")


def register_safety_routes(app, require_principal) -> None:

    @app.post("/v1/sos-events")
    async def create_sos(request: Request,
                         principal: VerifiedPrincipal = Depends(require_principal)):
        if app.state.engine is None:
            return _problem(503, "CONFIG_MISSING", "engine 未設定")
        try:
            safety_api.validate_idempotency_key(request.headers.get("Idempotency-Key"))
        except ValidationError as exc:
            return _problem(400, safety_api.HTTP_VALIDATION_FAILED, str(exc))
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return _problem(400, safety_api.HTTP_VALIDATION_FAILED, "request body 非合法 JSON")
        with db.request_context(app.state.engine, principal) as conn:
            store = SqlSafetyStore(conn)
            # device/asset site-scope 不變量已下沉至 create_sos_event（application 邊界、內部直呼亦擋）：
            # 跨站/跨租戶 device/asset→SiteScopeDenied→403；無效 uuid→ValidationError→400（Codex R3/R4）。
            try:
                receipt = create_sos_event(store, body, principal_id=principal.user_id)
            except Exception as exc:  # noqa: BLE001
                status, code, detail = safety_api.problem_for(exc)  # 未知例外會原樣擲出→500
                return _problem(status, code, detail)
        return JSONResponse(status_code=201, content=receipt.to_dict())

    @app.get("/v1/safety-events")
    def list_safety(request: Request,
                    principal: VerifiedPrincipal = Depends(require_principal)):
        if app.state.engine is None:
            return _problem(503, "CONFIG_MISSING", "engine 未設定")
        site_id = request.query_params.get("site_id")
        event_type = request.query_params.get("event_type")
        status = request.query_params.get("status")
        cursor = request.query_params.get("cursor")
        with db.request_context(app.state.engine, principal) as conn:
            store = SqlSafetyStore(conn)
            if site_id is not None:
                if not is_uuid(site_id):
                    return _problem(400, safety_api.HTTP_VALIDATION_FAILED, "site_id 須為 UUID")
                if not store.site_in_scope(site_id):
                    return _problem(403, safety_api.HTTP_SITE_SCOPE_DENIED, "site 不在當前情境")
            try:
                result = list_safety_events(store, site_id=site_id, event_type=event_type,
                                            status=status, cursor=cursor)
            except ValidationError as exc:
                return _problem(400, safety_api.HTTP_VALIDATION_FAILED, str(exc))
            items = [safety_api.safety_event_view(r) for r in result["items"]]
        return safety_api.list_response(items, result["next_cursor"])

    @app.get("/v1/safety-events/{event_id}")
    def get_safety(event_id: str, request: Request,
                   principal: VerifiedPrincipal = Depends(require_principal)):
        if app.state.engine is None:
            return _problem(503, "CONFIG_MISSING", "engine 未設定")
        with db.request_context(app.state.engine, principal) as conn:
            store = SqlSafetyStore(conn)
            try:
                row = get_safety_event(store, event_id)
            except ValidationError as exc:
                return _problem(400, safety_api.HTTP_VALIDATION_FAILED, str(exc))
            if row is None:
                return _problem(404, safety_api.HTTP_NOT_FOUND, "事件不存在或不在當前情境")
            detail = safety_api.safety_event_detail_view(row)
        return detail

    async def run_event_action(event_id: str, action: str, request: Request,
                               principal: VerifiedPrincipal):
        if app.state.engine is None:
            return _problem(503, "CONFIG_MISSING", "engine 未設定")
        try:
            idempotency_key = safety_api.validate_idempotency_key(
                request.headers.get("Idempotency-Key"))
            expected_version = safety_api.parse_if_match(request.headers.get("If-Match"))
            body = await request.json()
        except ValidationError as exc:
            return _problem(400, safety_api.HTTP_VALIDATION_FAILED, str(exc))
        except Exception:  # noqa: BLE001
            return _problem(400, safety_api.HTTP_VALIDATION_FAILED, "request body 非合法 JSON")
        try:
            with db.request_context(app.state.engine, principal) as conn:
                store = SqlSafetyStore(conn)
                row = apply_safety_event_action(
                    store, event_id=event_id, action=action, body=body,
                    principal_id=principal.user_id, idempotency_key=idempotency_key,
                    expected_version=expected_version,
                )
                return safety_api.safety_event_view(row)
        except Exception as exc:  # noqa: BLE001
            status, code, detail = safety_api.problem_for(exc)
            return _problem(status, code, detail)

    @app.post("/v1/safety-events/{event_id}:acknowledge")
    async def acknowledge_safety(event_id: str, request: Request,
                                 principal: VerifiedPrincipal = Depends(require_principal)):
        return await run_event_action(event_id, "acknowledge", request, principal)

    @app.post("/v1/safety-events/{event_id}:start-response")
    async def start_safety_response(event_id: str, request: Request,
                                    principal: VerifiedPrincipal = Depends(require_principal)):
        return await run_event_action(event_id, "start_response", request, principal)

    @app.post("/v1/safety-events/{event_id}:confirm")
    async def confirm_safety(event_id: str, request: Request,
                             principal: VerifiedPrincipal = Depends(require_principal)):
        return await run_event_action(event_id, "confirm", request, principal)

    @app.post("/v1/safety-events/{event_id}:resolve")
    async def resolve_safety(event_id: str, request: Request,
                             principal: VerifiedPrincipal = Depends(require_principal)):
        # 🔴 停用（Wilson 2026-10-27 裁定 D-resolve=A）：resolve 將事件設為不可逆終態＝「真人安全最終決策」紅線
        # （program-envelope 不做清單 :41，回 Wilson）。resolve 語意待 Wilson 另定才啟用；保留 acknowledge/start-response/confirm。
        return _problem(403, "SAFETY_RESOLVE_NOT_ENABLED",
                        "resolve（真人安全最終決策）為紅線、尚未啟用；待 Wilson 另定授權與流程")

    # dev-only 同源操作台（純 fetch、零 npm/React）：僅在環境變數 LOC_ENABLE_DEV_CONSOLE=1 時註冊，
    # 正式 create_app 預設不掛（Codex 模組複審 Minor：避免正式入口暴露 dev 操作台）。dev bootstrap 會設該旗標。
    if os.environ.get("LOC_ENABLE_DEV_CONSOLE") == "1":
        @app.get("/console/safety")
        def safety_console():
            path = _STATIC_DIR / "safety_console.html"
            if not path.exists():
                return _problem(404, safety_api.HTTP_NOT_FOUND, "console 未安裝")
            return HTMLResponse(content=path.read_text(encoding="utf-8"))
