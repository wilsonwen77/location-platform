"""PLATFORM-T06C 綁定資源路由。

對外實作 T02 已凍結契約：
  POST /v1/bindings                      bindDeviceToAsset → 201 Binding（+Idempotency-Key 自然冪等）
  POST /v1/bindings/{bindingId}:terminate terminateBinding → 200 Binding（填 valid_until）

沿用 apps/api-host/db.request_context 的 per-request 情境（SET LOCAL ROLE app_api + app.* → FORCE RLS），
把連線包成 SqlBindingRepository 交給 bindings domain/application，不另造情境。tenant/site/bound_by 一律由
情境決定、不採信 body。識別碼查找金鑰（HMAC）由 create_app 注入；缺金鑰→503 fail-closed，不以空金鑰服務。

冪等（Wilson 2026-10-21 採 A「自然冪等、不加 migration」）：建綁定前先查「同 device+asset+role 且有效」者，
存在回原筆（201、不重複建）；完整 header-keyed 重播去重另案（需冪等儲存表）。Idempotency-Key header 收下備查。

回應碼：400=VALIDATION_FAILED、404=NOT_FOUND（識別碼無法解析/跨租戶 asset 隱藏存在）、
409=BINDING_CONFLICT（primary 衝突/已解綁）、503=CONFIG_MISSING（HMAC 金鑰未注入）。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, Request
from fastapi.responses import JSONResponse

from api_host import db, security
from modules.bindings import domain as bindings_domain
from modules.bindings import application as bindings_app
from modules.bindings.adapters.sql import SqlBindingRepository
from modules.bindings.domain import (
    BindingConflict,
    BindingNotFound,
    IdentifierNotResolvable,
    StatusConflict,
    ValidationError,
)
from modules.identity.application import VerifiedPrincipal

# 契約 CreateBindingRequest 子集（較窄於資料表完整列舉；HTTP 層收斂）。
_C_IDTYPES = ("ble_mac", "ble_public_id", "app_instance", "serial")
_C_ROLES = ("primary_tag", "companion_mobile")
_C_METHODS = ("manual", "qr", "nfc", "admin")  # 契約 CreateBindingRequest.bind_method 含 admin


def _problem(status: int, code: str, detail: str = "") -> JSONResponse:
    body = {
        "type": "about:blank", "title": code, "status": status,
        "code": code, "trace_id": security.new_trace_id(),
    }
    if detail:
        body["detail"] = detail
    return JSONResponse(status_code=status, content=body, media_type="application/problem+json")


def _map_domain_error(exc: Exception) -> Optional[JSONResponse]:
    if isinstance(exc, IdentifierNotResolvable):
        return _problem(404, "NOT_FOUND")           # 隱藏存在性：識別碼在情境內無對應 device
    if isinstance(exc, BindingNotFound):
        return _problem(404, "NOT_FOUND")            # 跨租戶 asset/device 或不可見
    if isinstance(exc, BindingConflict):
        return _problem(409, "BINDING_CONFLICT")
    if isinstance(exc, StatusConflict):
        return _problem(409, "BINDING_CONFLICT")     # terminate：已解綁
    if isinstance(exc, ValidationError):
        return _problem(400, "VALIDATION_FAILED", str(exc))
    return None  # 非領域例外（AuthError 等）→ 交回上層


def register_binding_routes(app, require_principal, hmac_key: Optional[bytes]) -> None:

    def _key_or_503():
        if not isinstance(hmac_key, (bytes, bytearray)) or len(hmac_key) == 0:
            return _problem(503, "CONFIG_MISSING", "binding 識別碼 HMAC 金鑰未注入（fail-closed）")
        return None

    @app.post("/v1/bindings")
    async def bind_device_to_asset(request: Request,
                                   principal: VerifiedPrincipal = Depends(require_principal)):
        guard = _key_or_503()
        if guard is not None:
            return guard
        # 契約 Idempotency-Key：必填、UUID。retry 須重用同值同 body（自然冪等以 device+asset+role 回原筆）。
        idem = request.headers.get("Idempotency-Key")
        if not idem or not bindings_domain.is_uuid(idem):
            return _problem(400, "VALIDATION_FAILED", "Idempotency-Key header 必填且須為 UUID")
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return _problem(400, "VALIDATION_FAILED", "request body 非合法 JSON")
        # 驗證＋契約子集收斂（HTTP 層）。
        try:
            data = bindings_domain.validate_create_binding(body)
            if data.identifier_type not in _C_IDTYPES:
                raise ValidationError("identifier_type 非契約允許子集")
            if data.binding_role not in _C_ROLES:
                raise ValidationError("binding_role 非契約允許子集")
            if data.bind_method not in _C_METHODS:
                raise ValidationError("bind_method 非契約允許子集")
            digest = bindings_domain.lookup_hash(hmac_key, data.identifier_type, data.identifier_value)
        except ValidationError as exc:
            return _problem(400, "VALIDATION_FAILED", str(exc))
        try:
            with db.request_context(app.state.engine, principal) as conn:
                repo = SqlBindingRepository(conn)
                device_id = repo.resolve_device_id_by_identifier(digest, data.identifier_type)
                if device_id is None:
                    raise IdentifierNotResolvable()
                existing = repo.find_active_binding(device_id, data.asset_id, data.binding_role)
                if existing is not None:
                    binding = existing  # 自然冪等：同 device+asset+role 已有有效綁定→回原筆
                else:
                    if bindings_domain.requires_unique_active_primary(data.binding_role) \
                            and repo.has_active_primary_tag(device_id):
                        raise BindingConflict()
                    binding = repo.create_binding(device_id, data)
        except Exception as exc:  # noqa: BLE001
            mapped = _map_domain_error(exc)
            if mapped is None:
                raise
            return mapped
        resp = JSONResponse(status_code=201, content=binding.to_dict())
        resp.headers["Location"] = "/v1/bindings/" + binding.id
        return resp

    @app.post("/v1/bindings/{binding_id}:terminate")
    async def terminate_binding_route(binding_id: str, request: Request,
                                      principal: VerifiedPrincipal = Depends(require_principal)):
        guard = _key_or_503()
        if guard is not None:
            return guard
        # 契約 :terminate 亦帶必填 Idempotency-Key（UUID）。
        idem = request.headers.get("Idempotency-Key")
        if not idem or not bindings_domain.is_uuid(idem):
            return _problem(400, "VALIDATION_FAILED", "Idempotency-Key header 必填且須為 UUID")
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return _problem(400, "VALIDATION_FAILED", "request body 非合法 JSON")
        if not isinstance(body, dict):
            return _problem(400, "VALIDATION_FAILED", "request body 必須是 JSON 物件")
        extra = set(body.keys()) - {"reason"}
        if extra:  # 契約 terminate body additionalProperties:false
            return _problem(400, "VALIDATION_FAILED", "不允許的欄位: %s" % ",".join(sorted(extra)))
        reason = body.get("reason")
        if not isinstance(reason, str) or not (3 <= len(reason) <= 240):
            return _problem(400, "VALIDATION_FAILED", "reason 須為 3..240 字串")
        valid_until = datetime.now(timezone.utc).isoformat()  # 伺服器端權威結束時間（tz-aware）
        try:
            with db.request_context(app.state.engine, principal) as conn:
                binding = bindings_app.terminate_binding(SqlBindingRepository(conn), binding_id, valid_until)
        except Exception as exc:  # noqa: BLE001
            mapped = _map_domain_error(exc)
            if mapped is None:
                raise
            return mapped
        return binding.to_dict()
