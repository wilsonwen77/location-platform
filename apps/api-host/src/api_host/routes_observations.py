"""PLATFORM-T07C 觀測匯入路由：POST /v1/observations:batch（ingestObservationBatch）。

對外實作 T02 已凍結契約：裝置批次匯入（device bearer＋Idempotency-Key）→ 202 ObservationBatchAccepted
（accepted/partial＋item_errors 為 Problem 陣列）。沿用 db.request_context 的 per-request 情境
（SET LOCAL ROLE app_api + app.* → FORCE RLS），把連線包成 SqlObservationStore 交給 ingestion application。

授權說明（殘留）：契約 deviceBearerAuth 表示「access token 的 device 須＝body.device_id」。identity 尚未
簽發 device-subject token（屬 identity 另案），本卡以既有 principal bearer 建立租戶情境，並以「body.device_id
必須屬當前 RLS 情境（device 在租戶內）」近似之：跨租戶/不在情境之 device→403 TENANT_SCOPE_DENIED。
租戶隔離（真正安全性）由 0010 FORCE RLS＋複合 FK 保證。

回應碼（對齊契約）：202 accepted/partial；400 VALIDATION_FAILED（封套/全無效）；409 IDEMPOTENCY_PAYLOAD_MISMATCH；
413 PAYLOAD_TOO_LARGE（>100）；403 TENANT_SCOPE_DENIED（device 不在情境）；401 由 require_principal/AuthError。
"""
from __future__ import annotations

from typing import Any, Dict

from fastapi import Depends, Request
from fastapi.responses import JSONResponse

from api_host import db, security
from modules.identity.application import VerifiedPrincipal
from modules.ingestion import api as ingest_api
from modules.ingestion.adapters.sql import SqlObservationStore
from modules.ingestion.application import ingest_batch
from modules.ingestion.domain import (
    IdempotencyConflict,
    ValidationError,
    is_uuid,
    validate_batch_envelope,
)


def _problem(status: int, code: str, detail: str = "") -> JSONResponse:
    body: Dict[str, Any] = {
        "type": "about:blank", "title": code, "status": status,
        "code": code, "trace_id": security.new_trace_id(),
    }
    if detail:
        body["detail"] = detail
    return JSONResponse(status_code=status, content=body, media_type="application/problem+json")


def register_observation_routes(app, require_principal) -> None:

    @app.post("/v1/observations:batch")
    async def ingest_observation_batch(request: Request,
                                       principal: VerifiedPrincipal = Depends(require_principal)):
        if app.state.engine is None:
            return _problem(503, "CONFIG_MISSING", "engine 未設定")
        # 契約 Idempotency-Key：必填、UUID。
        idem = request.headers.get("Idempotency-Key")
        if not idem or not is_uuid(idem):
            return _problem(400, "VALIDATION_FAILED", "Idempotency-Key header 必填且須為 UUID")
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return _problem(400, "VALIDATION_FAILED", "request body 非合法 JSON")

        # 封套驗證（硬失敗→400/413）。
        try:
            envelope, _obs = validate_batch_envelope(body)
        except Exception as exc:  # noqa: BLE001
            mapped = ingest_api.classify_http_error(exc)
            if mapped is None:
                raise
            return _problem(mapped[0], mapped[1], str(exc))

        try:
            with db.request_context(app.state.engine, principal) as conn:
                store = SqlObservationStore(conn)
                # device 必須屬當前 RLS 情境（近似 device bearer 的「token device == body device」）。
                site_id = store.device_site_id(envelope.device_id)
                if site_id is None:
                    return _problem(403, ingest_api.HTTP_SCOPE_DENIED, "device 不在當前情境")
                # 匯入：封套（已驗）＋冪等＋逐筆＋綁定解析。
                result = ingest_batch(store, store, body)
                if result.status == "rejected":
                    # 全筆無效：無可接受觀測→400（不落庫）。errors 依契約 Problem.errors 形狀＝{field,reason}。
                    trace = security.new_trace_id()
                    body_out = {
                        "type": "about:blank", "title": "VALIDATION_FAILED", "status": 400,
                        "code": "VALIDATION_FAILED", "trace_id": trace,
                        "detail": "批次內所有觀測皆無效",
                        "errors": [{"field": "observations[%s]" % e.get("index"),
                                    "reason": str(e.get("detail", ""))} for e in result.item_errors],
                    }
                    return JSONResponse(status_code=400, content=body_out,
                                        media_type="application/problem+json")
                # accepted / partial：落庫（重放則略過寫入）。
                if not result.idempotent_replay:
                    reject_summary = {"rejected_count": result.rejected_count,
                                      "errors": result.item_errors}
                    store.persist(envelope, result.status, envelope.item_count,
                                  result.payload_sha256, reject_summary, result.items, site_id)
        except Exception as exc:  # noqa: BLE001
            mapped = ingest_api.classify_http_error(exc)
            if mapped is None:
                raise
            return _problem(mapped[0], mapped[1], str(exc))

        trace = security.new_trace_id()
        accepted: Dict[str, Any] = {
            "batch_id": result.batch_id,
            "status": result.status,
            "accepted_count": result.accepted_count,
            "rejected_count": result.rejected_count,
        }
        if result.item_errors:
            accepted["item_errors"] = [ingest_api.item_error_to_problem(e, trace) for e in result.item_errors]
        return JSONResponse(status_code=202, content=accepted)
