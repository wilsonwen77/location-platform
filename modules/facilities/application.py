"""facilities 應用層用例：列出目前情境可見的 sites。

tenant 隔離由 T03 FORCE RLS（app.current_tenant()）保證；site scope 由已驗證 ActiveContext
衍生的 app.site_ids 決定（adapter 內以 app.current_site_ids() 過濾）。本層只負責投影成契約結構，
不接受呼叫端指定租戶/站點（承接 T04：情境由 token 決定、不採信 request body）。
"""
from __future__ import annotations

from typing import Any, Dict, List

from .domain import (
    BUILDING_STATUSES,
    BuildingNotFound,
    ScopeDenied,
    ValidationError,
    VersionConflict,
    is_uuid,
    parse_if_match,
    validate_create_building,
    validate_update_building,
)
from .ports import BuildingRepository, FloorGeometryRepository, SiteRepository


def list_sites(repo: SiteRepository) -> List[Dict[str, Any]]:
    return [s.to_contract() for s in repo.list_sites()]


def list_floor_geometry(repo: FloorGeometryRepository, *, site_id: str,
                        floor_id: str | None = None) -> Dict[str, Any]:
    if not is_uuid(site_id):
        raise ValidationError("site_id 必須是 UUID")
    if floor_id is not None and not is_uuid(floor_id):
        raise ValidationError("floor_id 必須是 UUID")
    if not repo.site_in_scope(site_id):
        raise ScopeDenied()
    return {"items": [item.to_contract() for item in repo.list_floor_geometry(site_id, floor_id)]}


def list_buildings(repo: BuildingRepository, *, site_id: str,
                   status: str | None) -> Dict[str, Any]:
    if not is_uuid(site_id):
        raise ValidationError("site_id 必須是 UUID")
    if status is not None and status not in BUILDING_STATUSES:
        raise ValidationError("status 不在列舉")
    if not repo.site_in_scope(site_id):
        raise ScopeDenied()
    return {"items": [item.to_contract() for item in repo.list_buildings(site_id, status)]}


def create_building(repo: BuildingRepository, body: Any):
    values = validate_create_building(body)
    if not repo.site_in_scope(values["site_id"]):
        raise ScopeDenied()
    return repo.create_building(values)


def update_building(repo: BuildingRepository, building_id: str, site_id: str,
                    if_match: Any, body: Any):
    if not is_uuid(building_id):
        raise ValidationError("building_id 必須是 UUID")
    if not is_uuid(site_id):
        raise ValidationError("site_id 必須是 UUID")
    if not repo.site_in_scope(site_id):
        raise ScopeDenied()
    expected_version = parse_if_match(if_match)
    changes = validate_update_building(body)
    outcome, building = repo.update_building(
        building_id, site_id, expected_version, changes)
    if outcome == "not_found":
        raise BuildingNotFound()
    if outcome == "version_conflict":
        raise VersionConflict("版本已被別人更新")
    return building
