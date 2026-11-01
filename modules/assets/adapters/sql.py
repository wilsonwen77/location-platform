"""AssetRepository 的 SQLAlchemy 實作。

在「已由 apps/api-host/db.request_context 注入情境（SET LOCAL ROLE app_api + app.*）」的連線上執行。
承重鐵則：
- 新建 asset 的 installation_id/tenant_id **一律取 DB 情境函式** app.current_installation()/
  app.current_tenant()，絕不取自呼叫端（CreateAssetRequest 契約本就無 tenant 欄位）。
- site scope 以 0001 既有 app.current_site_ids() 於 SQL 內判斷（NULL＝租戶內全站）。
- tenant 隔離交給 T03 FORCE RLS；缺情境→current_*()為 NULL→RLS 比對不中→fail closed。
DB 完整性錯誤（複合 FK 23503、唯一碼 23505、CHECK 23514/長度 22001）轉成領域例外，不外洩 500。
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DataError, IntegrityError

from ..domain import Asset, AssetCodeConflict, CreateAssetData, ScopeDenied, ValidationError

_COLS = "id, site_id, asset_code, name, asset_type, home_zone_id, criticality, status, row_version"
# site scope 片段：情境未釘選 site（current_site_ids NULL）＝租戶內全站；否則限定這些 site。
_SCOPE = "(app.current_site_ids() IS NULL OR site_id = ANY(app.current_site_ids()))"


def _row_to_asset(r) -> Asset:
    return Asset(
        id=str(r[0]), site_id=str(r[1]), asset_code=r[2], name=r[3], asset_type=r[4],
        home_zone_id=(str(r[5]) if r[5] is not None else None),
        criticality=r[6], status=r[7], row_version=r[8],
    )


def _pgcode(exc: Exception) -> str:
    orig = getattr(exc, "orig", None)
    return getattr(orig, "pgcode", "") or ""


class SqlAssetRepository:
    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def site_in_scope(self, site_id: str) -> bool:
        val = self._conn.execute(
            text("SELECT app.current_site_ids() IS NULL "
                 "OR CAST(:sid AS uuid) = ANY(app.current_site_ids())"),
            {"sid": site_id},
        ).scalar()
        return bool(val)

    def list_assets(self, *, site_id: str, status: Optional[str],
                    asset_type: Optional[str], after_id: Optional[str], limit: int) -> List[Asset]:
        sql = (
            "SELECT " + _COLS + " FROM assets "
            "WHERE site_id = CAST(:site_id AS uuid) AND deleted_at IS NULL"
        )
        params = {"site_id": site_id, "limit": limit}
        if status is not None:
            sql += " AND status = :status"
            params["status"] = status
        if asset_type is not None:
            sql += " AND asset_type = :asset_type"
            params["asset_type"] = asset_type
        if after_id is not None:
            sql += " AND id > CAST(:after_id AS uuid)"
            params["after_id"] = after_id
        sql += " ORDER BY id LIMIT :limit"
        rows = self._conn.execute(text(sql), params).fetchall()
        return [_row_to_asset(r) for r in rows]

    def create_asset(self, data: CreateAssetData) -> Asset:
        try:
            row = self._conn.execute(
                text(
                    "INSERT INTO assets "
                    "(installation_id, tenant_id, site_id, asset_code, name, asset_type, "
                    " home_zone_id, criticality) "
                    "VALUES (app.current_installation(), app.current_tenant(), "
                    " CAST(:site_id AS uuid), :asset_code, :name, :asset_type, "
                    " CAST(:home_zone_id AS uuid), :criticality) "
                    "RETURNING " + _COLS
                ),
                {
                    "site_id": data.site_id, "asset_code": data.asset_code, "name": data.name,
                    "asset_type": data.asset_type, "home_zone_id": data.home_zone_id,
                    "criticality": data.criticality,
                },
            ).first()
        except IntegrityError as exc:
            code = _pgcode(exc)
            if code == "23503":   # 複合 FK (tenant_id, site_id)→sites：site 屬他租戶或不存在於本租戶
                raise ScopeDenied() from exc
            if code == "23505":   # 唯一索引 (tenant_id, asset_code) WHERE deleted_at IS NULL
                raise AssetCodeConflict() from exc
            if code in ("23514", "23502"):  # CHECK / NOT NULL（通常已於 domain 擋下）
                raise ValidationError("資料違反資料庫約束 (%s)" % code) from exc
            raise
        except DataError as exc:  # 22001 字串過長等
            raise ValidationError("資料格式不符 (%s)" % _pgcode(exc)) from exc
        if row is None:
            # INSERT RETURNING 應有列；無列＝RLS WITH CHECK 擋（情境不符）→ 視為 scope 拒絕。
            raise ScopeDenied()
        return _row_to_asset(row)

    def get_asset(self, asset_id: str) -> Optional[Asset]:
        row = self._conn.execute(
            text("SELECT " + _COLS + " FROM assets "
                 "WHERE id = CAST(:id AS uuid) AND deleted_at IS NULL AND " + _SCOPE),
            {"id": asset_id},
        ).first()
        return _row_to_asset(row) if row is not None else None

    def update_asset(self, asset_id: str, expected_row_version: int,
                     changes: dict) -> Tuple[str, Optional[Asset]]:
        set_parts = []
        params = {"id": asset_id, "expected": expected_row_version}
        for key, value in changes.items():
            if key == "home_zone_id":
                set_parts.append("home_zone_id = CAST(:home_zone_id AS uuid)")
                params["home_zone_id"] = value
            else:  # name / criticality / status（key 來自 domain 白名單，非使用者自由字串）
                set_parts.append("%s = :%s" % (key, key))
                params[key] = value
        set_clause = ", ".join(set_parts + ["row_version = row_version + 1", "updated_at = now()"])
        try:
            row = self._conn.execute(
                text(
                    "UPDATE assets SET " + set_clause +
                    " WHERE id = CAST(:id AS uuid) AND row_version = :expected "
                    "AND deleted_at IS NULL AND " + _SCOPE +
                    " RETURNING " + _COLS
                ),
                params,
            ).first()
        except DataError as exc:
            raise ValidationError("資料格式不符 (%s)" % _pgcode(exc)) from exc
        if row is not None:
            return ("updated", _row_to_asset(row))
        # 0 列：區分「版本不符」與「不存在/不可見」。
        exists = self._conn.execute(
            text("SELECT 1 FROM assets "
                 "WHERE id = CAST(:id AS uuid) AND deleted_at IS NULL AND " + _SCOPE),
            {"id": asset_id},
        ).first()
        return ("version_conflict", None) if exists is not None else ("not_found", None)
