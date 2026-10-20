"""BindingRepository 的 SQLAlchemy 實作（T06C；R1 退修修正：valid_from 下界＋site scope）。

在「已由 apps/api-host/db.request_context 注入情境（SET LOCAL ROLE app_api + app.*）」的連線上執行。
承重鐵則（對齊 T06A schema 0009、承接 T04）：
- 新建 binding 的 installation_id/tenant_id/bound_by 一律取 DB 情境函式
  app.current_installation()/app.current_tenant()/app.current_user_id()，絕不取自 request body。
- tenant 隔離＝0009 FORCE RLS；**site scope** 以 0001 既有 app.current_site_ids() 於 SQL 內判斷
  （NULL＝租戶內全站；否則 device/asset 的 site 必須落在允許集）——比照 assets adapter。
- 識別碼解析：(identifier_type, normalized_value_hash) 且目前有效（valid_from <= now() < valid_until 或 valid_until NULL）
  且 device 在 site scope 內。
- terminate 為原子條件寫入 UPDATE ... WHERE valid_until IS NULL（解綁＝填 valid_until、不刪）。
- 自然冪等（Wilson 採 A）：find_active_binding 供路由層回原筆。
DB 完整性錯誤（23505→BindingConflict、23503→BindingNotFound、23514/22001→ValidationError）轉領域例外，不外洩 500。
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DataError, IntegrityError

from ..domain import (
    Binding,
    BindingConflict,
    BindingNotFound,
    CreateBindingData,
    ValidationError,
)

_COLS = "id, asset_id, device_id, binding_role, valid_from, valid_until, bind_method"

# site scope：情境未釘選 site（current_site_ids NULL）＝租戶內全站；否則該 device 的 site 必須在允許集。
_DEV_IN_SCOPE = ("(app.current_site_ids() IS NULL OR EXISTS "
                 "(SELECT 1 FROM devices d WHERE d.id = adb.device_id AND d.site_id = ANY(app.current_site_ids())))")
_ASSET_IN_SCOPE = ("(app.current_site_ids() IS NULL OR EXISTS "
                   "(SELECT 1 FROM assets a WHERE a.id = adb.asset_id AND a.site_id = ANY(app.current_site_ids())))")


def _row_to_binding(r) -> Binding:
    return Binding(
        id=str(r[0]), asset_id=str(r[1]), device_id=str(r[2]), binding_role=r[3],
        valid_from=r[4].isoformat() if r[4] is not None else None,
        valid_until=(r[5].isoformat() if r[5] is not None else None),
        bind_method=r[6],
    )


def _pgcode(exc: Exception) -> str:
    orig = getattr(exc, "orig", None)
    return getattr(orig, "pgcode", "") or ""


class SqlBindingRepository:
    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def resolve_device_id_by_identifier(self, lookup_hash: bytes, identifier_type: str) -> Optional[str]:
        # 目前有效＝valid_from <= now() 且（valid_until NULL 或 > now()）；且 device 在 site scope 內。
        row = self._conn.execute(
            text(
                "SELECT di.device_id FROM device_identifiers di "
                "JOIN devices d ON d.id = di.device_id "
                "WHERE di.identifier_type = :itype AND di.normalized_value_hash = :h "
                "AND di.valid_from <= now() AND (di.valid_until IS NULL OR di.valid_until > now()) "
                "AND (app.current_site_ids() IS NULL OR d.site_id = ANY(app.current_site_ids())) "
                "ORDER BY di.valid_from DESC LIMIT 1"
            ),
            {"itype": identifier_type, "h": lookup_hash},
        ).first()
        return str(row[0]) if row is not None else None

    def _asset_site_in_scope(self, asset_id: str) -> bool:
        val = self._conn.execute(
            text("SELECT app.current_site_ids() IS NULL OR EXISTS "
                 "(SELECT 1 FROM assets WHERE id = CAST(:a AS uuid) AND site_id = ANY(app.current_site_ids()))"),
            {"a": asset_id},
        ).scalar()
        return bool(val)

    def _device_site_in_scope(self, device_id: str) -> bool:
        val = self._conn.execute(
            text("SELECT app.current_site_ids() IS NULL OR EXISTS "
                 "(SELECT 1 FROM devices WHERE id = CAST(:d AS uuid) AND site_id = ANY(app.current_site_ids()))"),
            {"d": device_id},
        ).scalar()
        return bool(val)

    def has_active_primary_tag(self, device_id: str) -> bool:
        row = self._conn.execute(
            text(
                "SELECT 1 FROM asset_device_bindings adb "
                "WHERE adb.device_id = CAST(:d AS uuid) AND adb.binding_role = 'primary_tag' "
                "AND adb.valid_until IS NULL AND " + _DEV_IN_SCOPE + " LIMIT 1"
            ),
            {"d": device_id},
        ).first()
        return row is not None

    def find_active_binding(self, device_id: str, asset_id: str, binding_role: str) -> Optional[Binding]:
        row = self._conn.execute(
            text(
                "SELECT " + _COLS + " FROM asset_device_bindings adb "
                "WHERE adb.device_id = CAST(:d AS uuid) AND adb.asset_id = CAST(:a AS uuid) "
                "AND adb.binding_role = :r AND adb.valid_until IS NULL "
                "AND " + _ASSET_IN_SCOPE + " AND " + _DEV_IN_SCOPE + " "
                "ORDER BY adb.valid_from DESC LIMIT 1"
            ),
            {"d": device_id, "a": asset_id, "r": binding_role},
        ).first()
        return _row_to_binding(row) if row is not None else None

    def create_binding(self, device_id: str, data: CreateBindingData) -> Binding:
        # site scope：asset 與 device 皆須在允許集（雙側；device 雖已於 resolve 階段 scoped，create 再驗一次防禦）。
        if not self._asset_site_in_scope(data.asset_id) or not self._device_site_in_scope(device_id):
            raise BindingNotFound()
        try:
            row = self._conn.execute(
                text(
                    "INSERT INTO asset_device_bindings "
                    "(installation_id, tenant_id, asset_id, device_id, binding_role, bound_by, bind_method, verification) "
                    "VALUES (app.current_installation(), app.current_tenant(), "
                    " CAST(:asset_id AS uuid), CAST(:device_id AS uuid), :binding_role, "
                    " app.current_user_id(), :bind_method, '{}'::jsonb) "
                    "RETURNING " + _COLS
                ),
                {
                    "asset_id": data.asset_id, "device_id": device_id,
                    "binding_role": data.binding_role, "bind_method": data.bind_method,
                },
            ).first()
        except IntegrityError as exc:
            code = _pgcode(exc)
            if code == "23505":
                raise BindingConflict() from exc
            if code == "23503":
                raise BindingNotFound() from exc
            if code in ("23514", "23502"):
                raise ValidationError("資料違反資料庫約束 (%s)" % code) from exc
            raise
        except DataError as exc:
            raise ValidationError("資料格式不符 (%s)" % _pgcode(exc)) from exc
        if row is None:
            raise BindingNotFound()
        return _row_to_binding(row)

    def get_binding(self, binding_id: str) -> Optional[Binding]:
        row = self._conn.execute(
            text("SELECT " + _COLS + " FROM asset_device_bindings adb "
                 "WHERE adb.id = CAST(:id AS uuid) AND " + _ASSET_IN_SCOPE + " AND " + _DEV_IN_SCOPE),
            {"id": binding_id},
        ).first()
        return _row_to_binding(row) if row is not None else None

    def terminate_binding(self, binding_id: str, valid_until: str) -> Tuple[str, Optional[Binding]]:
        # 結束時間以 DB 權威 now() 寫入（同一 DB 時鐘，必 > valid_from；避免主機/容器時鐘偏移違反
        # valid_window CHECK）。呼叫端傳入的 valid_until 已於 application 驗為合法 tz-aware ISO（契約），
        # 作為語意輸入；實際落庫值取 DB now() 以保單調正確。
        _ = valid_until
        try:
            row = self._conn.execute(
                text(
                    "UPDATE asset_device_bindings AS adb SET valid_until = now() "
                    "WHERE adb.id = CAST(:id AS uuid) AND adb.valid_until IS NULL "
                    "AND " + _ASSET_IN_SCOPE + " AND " + _DEV_IN_SCOPE + " "
                    "RETURNING " + _COLS
                ),
                {"id": binding_id},
            ).first()
        except (IntegrityError, DataError) as exc:
            raise ValidationError("terminate valid_until 不合法 (%s)" % _pgcode(exc)) from exc
        if row is not None:
            return ("updated", _row_to_binding(row))
        # 0 列：區分「已解綁/不在 scope」與「不存在」。只在 site scope 內查存在性（隱藏範圍外存在性）。
        exists = self._conn.execute(
            text("SELECT 1 FROM asset_device_bindings adb "
                 "WHERE adb.id = CAST(:id AS uuid) AND " + _ASSET_IN_SCOPE + " AND " + _DEV_IN_SCOPE),
            {"id": binding_id},
        ).first()
        return ("conflict", None) if exists is not None else ("not_found", None)

    def list_bindings_for_asset(self, asset_id: str) -> List[Binding]:
        rows = self._conn.execute(
            text("SELECT " + _COLS + " FROM asset_device_bindings adb "
                 "WHERE adb.asset_id = CAST(:a AS uuid) AND " + _ASSET_IN_SCOPE + " AND " + _DEV_IN_SCOPE + " "
                 "ORDER BY adb.valid_from DESC"),
            {"a": asset_id},
        ).fetchall()
        return [_row_to_binding(r) for r in rows]
