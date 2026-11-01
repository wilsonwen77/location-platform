"""PLATFORM-T05 業務資源路由。

對外實作 T02 已凍結契約既有端點：
  GET   /v1/sites              listSites   → {items:[Base_Site]}
  GET   /v1/assets             listAssets  → Base_AssetPage（site_id 必填、status/cursor/limit）
  POST  /v1/assets             createAsset → 201 Base_Asset（+Location）
  GET   /v1/assets/{assetId}   getAsset    → Base_AssetDetail
  PATCH /v1/assets/{assetId}   updateAsset → 200 Base_Asset（If-Match 樂觀鎖）

沿用 apps/api-host/db.request_context 的 per-request 情境（SET LOCAL ROLE app_api + app.* →
FORCE RLS），把連線包成模組 repo 交給 facilities/assets application 用例，不另造情境機制。
領域例外→契約 Problem（application/problem+json）。tenant/site 一律由情境決定、不採信 request body。

回應碼說明：403=SITE_SCOPE_DENIED、428=AGGREGATE_VERSION_CONFLICT（契約把版本衝突綁 PreconditionRequired；
缺 If-Match 與版本不符同此對）、409=ASSET_CODE_CONFLICT、404=NOT_FOUND、400=VALIDATION_FAILED。
NOT_FOUND / VALIDATION_FAILED / ASSET_CODE_CONFLICT 為中性碼：T02 凍結 catalog 未定義泛用驗證/未找到/
唯一碼（NotFound 刻意無業務碼以隱藏存在），而 Problem.code schema 必填 → 使用中性碼，未改契約源。
"""
from __future__ import annotations

from typing import Optional

from fastapi import Depends, Query, Request
from fastapi.responses import JSONResponse

from api_host import db, security
from modules.authorization import domain as authorization_domain
from modules.authorization.application import require_capability
from modules.authorization.adapters.sql import SqlCapabilityRepository
from modules.assets import application as assets_app
from modules.assets import domain as assets_domain
from modules.assets.adapters.sql import SqlAssetRepository
from modules.assets.domain import (
    STATUSES,
    AssetCodeConflict,
    AssetNotFound,
    ScopeDenied,
    ValidationError,
    VersionConflict,
)
from modules.facilities import application as facilities_app
from modules.facilities import domain as facilities_domain
from modules.facilities.adapters.sql import SqlBuildingRepository, SqlFloorGeometryRepository, SqlSiteRepository
from modules.identity.application import VerifiedPrincipal


def _problem(status: int, code: str, detail: str = "") -> JSONResponse:
    body = {
        "type": "about:blank", "title": code, "status": status,
        "code": code, "trace_id": security.new_trace_id(),
    }
    if detail:
        body["detail"] = detail
    return JSONResponse(status_code=status, content=body, media_type="application/problem+json")


def _map_domain_error(exc: Exception) -> Optional[JSONResponse]:
    if isinstance(exc, authorization_domain.PermissionDenied):
        return _problem(403, "PERMISSION_DENIED")
    if isinstance(exc, (ScopeDenied, facilities_domain.ScopeDenied)):
        return _problem(403, "SITE_SCOPE_DENIED")
    if isinstance(exc, (AssetNotFound, facilities_domain.BuildingNotFound)):
        return _problem(404, "NOT_FOUND")
    if isinstance(exc, (VersionConflict, facilities_domain.VersionConflict)):
        return _problem(428, "AGGREGATE_VERSION_CONFLICT")
    if isinstance(exc, facilities_domain.BuildingCodeConflict):
        return _problem(409, "BUILDING_CODE_CONFLICT")
    if isinstance(exc, AssetCodeConflict):
        return _problem(409, "ASSET_CODE_CONFLICT")
    if isinstance(exc, (ValidationError, facilities_domain.ValidationError,
                        authorization_domain.ValidationError)):
        return _problem(400, "VALIDATION_FAILED", str(exc))
    return None  # 非領域例外（如 AuthError）→ 交回上層處理器


def register_resource_routes(app, require_principal) -> None:

    @app.get("/v1/sites")
    def list_sites(principal: VerifiedPrincipal = Depends(require_principal)):
        with db.request_context(app.state.engine, principal) as conn:
            items = facilities_app.list_sites(SqlSiteRepository(conn))
        return {"items": items}

    @app.get("/v1/buildings")
    def list_buildings(
        principal: VerifiedPrincipal = Depends(require_principal),
        site_id: Optional[str] = Query(default=None),
        status: Optional[str] = Query(default=None),
        asset_type: Optional[str] = Query(default=None),
    ):
        if not facilities_domain.is_uuid(site_id):
            return _problem(400, "VALIDATION_FAILED", "site_id query 必須是 UUID")
        if status is not None and status not in facilities_domain.BUILDING_STATUSES:
            return _problem(400, "VALIDATION_FAILED", "status 不在列舉")
        try:
            with db.request_context(app.state.engine, principal) as conn:
                require_capability(
                    SqlCapabilityRepository(conn), principal_id=principal.user_id,
                    capability_code="facilities.building.read", site_id=site_id)
                return facilities_app.list_buildings(
                    SqlBuildingRepository(conn), site_id=site_id, status=status)
        except Exception as exc:  # noqa: BLE001
            mapped = _map_domain_error(exc)
            if mapped is None:
                raise
            return mapped

    @app.get("/v1/floors/geometry")
    def list_floor_geometry(
        principal: VerifiedPrincipal = Depends(require_principal),
        site_id: Optional[str] = Query(default=None),
        floor_id: Optional[str] = Query(default=None),
    ):
        if not facilities_domain.is_uuid(site_id):
            return _problem(400, "VALIDATION_FAILED", "site_id query 必須是 UUID")
        if floor_id is not None and not facilities_domain.is_uuid(floor_id):
            return _problem(400, "VALIDATION_FAILED", "floor_id query 必須是 UUID")
        try:
            with db.request_context(app.state.engine, principal) as conn:
                require_capability(
                    SqlCapabilityRepository(conn), principal_id=principal.user_id,
                    capability_code="facilities.building.read", site_id=site_id)
                return facilities_app.list_floor_geometry(
                    SqlFloorGeometryRepository(conn), site_id=site_id, floor_id=floor_id)
        except Exception as exc:  # noqa: BLE001
            mapped = _map_domain_error(exc)
            if mapped is None:
                raise
            return mapped

    @app.post("/v1/buildings")
    async def create_building(
        request: Request,
        principal: VerifiedPrincipal = Depends(require_principal),
    ):
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return _problem(400, "VALIDATION_FAILED", "request body 非合法 JSON")
        try:
            values = facilities_domain.validate_create_building(body)
            site_id = values["site_id"]
            with db.request_context(app.state.engine, principal) as conn:
                require_capability(
                    SqlCapabilityRepository(conn), principal_id=principal.user_id,
                    capability_code="facilities.building.manage", site_id=site_id)
                building = facilities_app.create_building(SqlBuildingRepository(conn), body)
        except Exception as exc:  # noqa: BLE001
            mapped = _map_domain_error(exc)
            if mapped is None:
                raise
            return mapped
        response = JSONResponse(status_code=201, content=building.to_contract())
        response.headers["Location"] = "/v1/buildings/" + building.id
        return response

    @app.patch("/v1/buildings/{building_id}")
    async def update_building(
        building_id: str,
        request: Request,
        site_id: Optional[str] = Query(default=None),
        principal: VerifiedPrincipal = Depends(require_principal),
    ):
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = None
        if not facilities_domain.is_uuid(site_id):
            return _problem(400, "VALIDATION_FAILED", "site_id query 必須是 UUID")
        try:
            with db.request_context(app.state.engine, principal) as conn:
                require_capability(
                    SqlCapabilityRepository(conn), principal_id=principal.user_id,
                    capability_code="facilities.building.manage", site_id=site_id)
                building = facilities_app.update_building(
                    SqlBuildingRepository(conn), building_id, site_id,
                    request.headers.get("If-Match"), body)
        except Exception as exc:  # noqa: BLE001
            mapped = _map_domain_error(exc)
            if mapped is None:
                raise
            return mapped
        return building.to_contract()

    @app.get("/v1/assets")
    def list_assets(
        principal: VerifiedPrincipal = Depends(require_principal),
        site_id: Optional[str] = Query(default=None),
        status: Optional[str] = Query(default=None),
        cursor: Optional[str] = Query(default=None),
        limit: int = Query(default=50),
    ):
        if site_id is None:
            return _problem(400, "VALIDATION_FAILED", "site_id query 必填")
        if status is not None and status not in STATUSES:
            return _problem(400, "VALIDATION_FAILED", "status 不在列舉")
        if limit < 1 or limit > 200:
            return _problem(400, "VALIDATION_FAILED", "limit 須 1..200")
        try:
            with db.request_context(app.state.engine, principal) as conn:
                require_capability(
                    SqlCapabilityRepository(conn), principal_id=principal.user_id,
                    capability_code="assets.asset.read", site_id=site_id)
                return assets_app.list_assets(
                    SqlAssetRepository(conn), site_id=site_id, status=status, asset_type=asset_type,
                    cursor=cursor, limit=limit,
                )
        except Exception as exc:  # noqa: BLE001
            mapped = _map_domain_error(exc)
            if mapped is None:
                raise
            return mapped

    @app.post("/v1/assets")
    async def create_asset(request: Request,
                           principal: VerifiedPrincipal = Depends(require_principal)):
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return _problem(400, "VALIDATION_FAILED", "request body 非合法 JSON")
        try:
            values = assets_domain.validate_create(body)
            with db.request_context(app.state.engine, principal) as conn:
                require_capability(
                    SqlCapabilityRepository(conn), principal_id=principal.user_id,
                    capability_code="assets.asset.manage", site_id=values.site_id)
                asset = assets_app.create_asset(SqlAssetRepository(conn), body)
        except Exception as exc:  # noqa: BLE001
            mapped = _map_domain_error(exc)
            if mapped is None:
                raise
            return mapped
        resp = JSONResponse(status_code=201, content=asset.to_contract())
        resp.headers["Location"] = "/v1/assets/" + asset.id
        return resp

    @app.get("/v1/assets/{asset_id}")
    def get_asset(asset_id: str,
                  principal: VerifiedPrincipal = Depends(require_principal)):
        try:
            with db.request_context(app.state.engine, principal) as conn:
                repository = SqlAssetRepository(conn)
                asset = assets_app.get_asset(repository, asset_id)
                require_capability(
                    SqlCapabilityRepository(conn), principal_id=principal.user_id,
                    capability_code="assets.asset.read", site_id=asset.site_id)
        except Exception as exc:  # noqa: BLE001
            mapped = _map_domain_error(exc)
            if mapped is None:
                raise
            return mapped
        return asset.to_detail_contract()

    @app.patch("/v1/assets/{asset_id}")
    async def update_asset(asset_id: str, request: Request,
                           principal: VerifiedPrincipal = Depends(require_principal)):
        if_match = request.headers.get("If-Match")
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = None  # 缺 If-Match 會先 428；否則 domain 以 ValidationError 回 400
        try:
            with db.request_context(app.state.engine, principal) as conn:
                repository = SqlAssetRepository(conn)
                current = assets_app.get_asset(repository, asset_id)
                require_capability(
                    SqlCapabilityRepository(conn), principal_id=principal.user_id,
                    capability_code="assets.asset.manage", site_id=current.site_id)
                asset = assets_app.update_asset(
                    repository, asset_id, if_match, body)
        except Exception as exc:  # noqa: BLE001
            mapped = _map_domain_error(exc)
            if mapped is None:
                raise
            return mapped
        return asset.to_contract()

    # 角色管理保持獨立模組；這裡只利用既有已掛載入口接線，避免和其他 writer 同改 main.py。
    from api_host.routes_authorization import register_authorization_routes
    register_authorization_routes(app, require_principal)
