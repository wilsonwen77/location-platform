"""SiteRepository 的 SQLAlchemy 實作。

在「已由 apps/api-host/db.request_context 注入情境（SET LOCAL ROLE app_api + app.*）」的連線上查詢。
tenant 隔離交給 T03 FORCE RLS；site scope 以 0001 既有的 app.current_site_ids() 於 SQL 內過濾
（回 NULL＝租戶內全站，非空＝只見這些 site），不在此重寫情境、不採信任何呼叫端傳入的範圍。
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DataError, IntegrityError

from ..domain import Building, BuildingCodeConflict, FloorGeometry, FloorZone, ScopeDenied, Site, ValidationError

_SELECT_COLS = "id, code, name, site_type, timezone, status"
_BUILDING_COLS = "id, site_id, code, name, display_order, status, row_version"


def _building(row) -> Building:
    return Building(
        id=str(row[0]), site_id=str(row[1]), code=row[2], name=row[3],
        display_order=row[4], status=row[5], row_version=row[6],
    )


def _sqlstate(exc: IntegrityError) -> Optional[str]:
    return getattr(exc.orig, "sqlstate", None) or getattr(exc.orig, "pgcode", None)


class SqlSiteRepository:
    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def context_site_ids(self) -> Optional[List[str]]:
        raw = self._conn.execute(text("SELECT current_setting('app.site_ids', true)")).scalar()
        ids = [s for s in (raw or "").split(",") if s]
        return ids or None

    def list_sites(self) -> List[Site]:
        rows = self._conn.execute(text(
            "SELECT " + _SELECT_COLS + " FROM sites "
            "WHERE (app.current_site_ids() IS NULL OR id = ANY(app.current_site_ids())) "
            "ORDER BY code"
        )).fetchall()
        return [
            Site(id=str(r[0]), code=r[1], name=r[2], site_type=r[3], timezone=r[4], status=r[5])
            for r in rows
        ]


class SqlBuildingRepository:
    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def site_in_scope(self, site_id: str) -> bool:
        # sites 自身也受 FORCE RLS 保護；因此跨租戶 UUID 不會被當成可見站點。
        return bool(self._conn.execute(
            text(
                "SELECT EXISTS(SELECT 1 FROM sites WHERE id = CAST(:site_id AS uuid) "
                "AND (app.current_site_ids() IS NULL OR id = ANY(app.current_site_ids())))"
            ),
            {"site_id": site_id},
        ).scalar())

    def list_buildings(self, site_id: str, status: Optional[str]) -> List[Building]:
        sql = "SELECT " + _BUILDING_COLS + " FROM buildings WHERE site_id = CAST(:site_id AS uuid)"
        params = {"site_id": site_id}
        if status is not None:
            sql += " AND status = :status"
            params["status"] = status
        sql += " ORDER BY display_order, code"
        rows = self._conn.execute(text(sql), params).fetchall()
        return [_building(row) for row in rows]

    def create_building(self, values: Dict[str, Any]) -> Building:
        try:
            row = self._conn.execute(text(
                "INSERT INTO buildings "
                "(installation_id, tenant_id, site_id, code, name, display_order) "
                "VALUES (app.current_installation(), app.current_tenant(), "
                "CAST(:site_id AS uuid), :code, :name, :display_order) "
                "RETURNING " + _BUILDING_COLS
            ), values).one()
        except IntegrityError as exc:
            if _sqlstate(exc) == "23505":
                raise BuildingCodeConflict() from exc
            if _sqlstate(exc) == "23503":
                raise ScopeDenied() from exc
            raise
        except DataError as exc:
            raise ValidationError("資料庫拒絕欄位格式") from exc
        return _building(row)

    def update_building(self, building_id: str, site_id: str, expected_version: int,
                        changes: Dict[str, Any]) -> Tuple[str, Optional[Building]]:
        setters = {
            "name": "name = :name",
            "display_order": "display_order = :display_order",
            "status": "status = :status",
        }
        set_sql = ", ".join(setters[name] for name in changes)
        params = dict(changes, building_id=building_id, site_id=site_id,
                      expected_version=expected_version)
        try:
            row = self._conn.execute(text(
                "UPDATE buildings SET " + set_sql +
                ", row_version = row_version + 1, updated_at = now() "
                "WHERE id = CAST(:building_id AS uuid) "
                "AND site_id = CAST(:site_id AS uuid) "
                "AND row_version = :expected_version RETURNING " + _BUILDING_COLS
            ), params).fetchone()
        except DataError as exc:
            raise ValidationError("資料庫拒絕欄位格式") from exc
        if row is not None:
            return "updated", _building(row)
        exists = self._conn.execute(text(
            "SELECT EXISTS(SELECT 1 FROM buildings "
            "WHERE id = CAST(:building_id AS uuid) "
            "AND site_id = CAST(:site_id AS uuid))"
        ), {"building_id": building_id, "site_id": site_id}).scalar()
        return ("version_conflict", None) if exists else ("not_found", None)


class SqlFloorGeometryRepository:
    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def site_in_scope(self, site_id: str) -> bool:
        return bool(self._conn.execute(text(
            "SELECT EXISTS(SELECT 1 FROM sites WHERE id = CAST(:site_id AS uuid) "
            "AND (app.current_site_ids() IS NULL OR id = ANY(app.current_site_ids())))"
        ), {"site_id": site_id}).scalar())

    def list_floor_geometry(self, site_id: str, floor_id: Optional[str] = None) -> List[FloorGeometry]:
        sql = (
            "SELECT f.id, f.site_id, f.code, f.name, f.level_number, f.scale_m_per_unit, "
            "COALESCE(json_agg(json_build_object('id', z.id, 'code', z.code, 'name', z.name, "
            "'zone_type', z.zone_type, 'polygon', ST_AsGeoJSON(z.polygon_local)::json) "
            "ORDER BY z.code) FILTER (WHERE z.id IS NOT NULL), '[]'::json) "
            "FROM floors f LEFT JOIN zones z ON z.floor_id = f.id AND z.site_id = f.site_id "
            "AND z.status = 'active' WHERE f.site_id = CAST(:site_id AS uuid) AND f.status = 'active'"
        )
        params: Dict[str, Any] = {"site_id": site_id}
        if floor_id is not None:
            sql += " AND f.id = CAST(:floor_id AS uuid)"
            params["floor_id"] = floor_id
        sql += " GROUP BY f.id, f.site_id, f.code, f.name, f.level_number, f.scale_m_per_unit ORDER BY f.level_number, f.code"
        result: List[FloorGeometry] = []
        for row in self._conn.execute(text(sql), params).fetchall():
            raw_zones = row[6] if isinstance(row[6], list) else json.loads(row[6])
            zones: List[FloorZone] = []
            points: List[List[float]] = []
            for raw in raw_zones:
                coordinates = raw.get("polygon", {}).get("coordinates", [[]])[0]
                polygon = [[float(point[0]), float(point[1])] for point in coordinates]
                zones.append(FloorZone(id=str(raw["id"]), code=raw["code"], name=raw["name"],
                                       zone_type=raw["zone_type"], polygon=polygon))
                points.extend(polygon)
            xs = [p[0] for p in points] or [0.0, 1.0]
            ys = [p[1] for p in points] or [0.0, 1.0]
            result.append(FloorGeometry(
                id=str(row[0]), site_id=str(row[1]), code=row[2], name=row[3],
                level_number=float(row[4]), scale_m_per_unit=float(row[5]),
                width_m=max(xs) - min(xs) or 1.0, height_m=max(ys) - min(ys) or 1.0,
                zones=zones,
            ))
        return result
