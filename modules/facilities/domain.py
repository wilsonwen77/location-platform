"""facilities（sites）領域模型：Site 實體與契約投影。

純標準庫（dataclasses），不依賴 fastapi/sqlalchemy，供 application/adapter 共用與單元測試。
對外結構對齊 T02 已凍結契約 Base_Site（id, code, name, site_type, timezone, status）。
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

BUILDING_STATUSES = ("active", "inactive")


class ValidationError(Exception):
    """查詢參數格式不合法。"""


class ScopeDenied(Exception):
    """要求的 site 不在目前已驗證情境可見範圍。"""


class BuildingNotFound(Exception):
    """大樓不存在，或不在呼叫者可見的站點內。"""


class VersionConflict(Exception):
    """If-Match 版本缺失、格式錯誤或已過期。"""


class BuildingCodeConflict(Exception):
    """同一站點內的大樓代碼重複。"""


@dataclass(frozen=True)
class FloorZone:
    id: str
    code: str
    name: str
    zone_type: str
    polygon: List[List[float]]

    def to_contract(self) -> Dict[str, Any]:
        return {"id": self.id, "code": self.code, "name": self.name,
                "zone_type": self.zone_type, "polygon": self.polygon}


@dataclass(frozen=True)
class FloorGeometry:
    id: str
    site_id: str
    code: str
    name: str
    level_number: float
    scale_m_per_unit: float
    width_m: float
    height_m: float
    zones: List[FloorZone]

    def to_contract(self) -> Dict[str, Any]:
        return {
            "floor_id": self.id, "site_id": self.site_id, "code": self.code,
            "name": self.name, "level_number": self.level_number,
            "scale_m_per_unit": self.scale_m_per_unit,
            "width_m": self.width_m, "height_m": self.height_m,
            "walls": [], "zones": [zone.to_contract() for zone in self.zones],
        }


def is_uuid(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


@dataclass(frozen=True)
class Site:
    id: str
    code: str
    name: str
    site_type: str
    timezone: str
    status: str

    def to_contract(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "code": self.code,
            "name": self.name,
            "site_type": self.site_type,
            "timezone": self.timezone,
            "status": self.status,
        }


@dataclass(frozen=True)
class Building:
    id: str
    site_id: str
    code: str
    name: str
    display_order: int
    status: str
    row_version: int

    def to_contract(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "site_id": self.site_id,
            "code": self.code,
            "name": self.name,
            "display_order": self.display_order,
            "status": self.status,
            "row_version": self.row_version,
        }


CREATE_BUILDING_FIELDS = frozenset(("site_id", "code", "name", "display_order"))
UPDATE_BUILDING_FIELDS = frozenset(("name", "display_order", "status"))


def _validate_building_values(body: Any, allowed: frozenset[str], *, require_all: bool) -> Dict[str, Any]:
    if not isinstance(body, dict):
        raise ValidationError("body 必須是 JSON object")
    unknown = set(body) - allowed
    if unknown:
        raise ValidationError("不允許的欄位: " + ",".join(sorted(unknown)))
    if require_all and allowed - set(body):
        raise ValidationError("缺少欄位: " + ",".join(sorted(allowed - set(body))))
    if not body:
        raise ValidationError("至少要提供一個可修改欄位")
    values = dict(body)
    if "site_id" in values and not is_uuid(values["site_id"]):
        raise ValidationError("site_id 必須是 UUID")
    for name, maximum in (("code", 32), ("name", 80)):
        if name in values and (not isinstance(values[name], str) or not values[name] or len(values[name]) > maximum):
            raise ValidationError("%s 必須是 1..%d 字元" % (name, maximum))
    if "display_order" in values and (type(values["display_order"]) is not int or not -32768 <= values["display_order"] <= 32767):
        raise ValidationError("display_order 必須是 -32768..32767 整數")
    if "status" in values and values["status"] not in BUILDING_STATUSES:
        raise ValidationError("status 不在列舉")
    return values


def validate_create_building(body: Any) -> Dict[str, Any]:
    return _validate_building_values(body, CREATE_BUILDING_FIELDS, require_all=True)


def validate_update_building(body: Any) -> Dict[str, Any]:
    return _validate_building_values(body, UPDATE_BUILDING_FIELDS, require_all=False)


def parse_if_match(value: Any) -> int:
    if not isinstance(value, str) or not re.fullmatch(r'"[1-9][0-9]*"', value):
        raise VersionConflict('If-Match 必須是加上雙引號的正整數版本，例如 "3"')
    return int(value[1:-1])
