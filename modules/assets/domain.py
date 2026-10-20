"""assets 領域模型：Asset 實體、建立/更新請求的純驗證、樂觀鎖 If-Match 解析、領域例外。

純標準庫（re/uuid/dataclasses），不依賴 fastapi/sqlalchemy，供 application/adapter 共用與單元測試。
對外結構對齊 T02 已凍結契約 Base_Asset / CreateAssetRequest / UpdateAssetRequest。

鐵則（承接 T04）：request body 絕不攜帶 tenant；tenant/installation 由 DB 情境函式寫入（見 adapter）。
本層只驗證「值本身是否合法」，不決定租戶/站點授權（授權在 application＋RLS/情境）。
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any, Dict, Optional

ASSET_TYPES = ("person", "equipment", "tool", "vehicle", "product", "other")
CRITICALITIES = ("low", "normal", "high", "critical")
STATUSES = ("active", "inactive", "lost", "maintenance")

_CODE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_IFMATCH_RE = re.compile(r'^"([1-9][0-9]*)"$')

_CREATE_ALLOWED = {"site_id", "asset_code", "name", "asset_type", "home_zone_id", "criticality"}
_UPDATE_ALLOWED = {"name", "home_zone_id", "criticality", "status"}


# ── 領域例外（對外 HTTP 映射由 api-host routes 負責）────────────────
class ValidationError(Exception):
    """請求結構/值不合法（對應契約 ValidationFailed / 400）。"""


class ScopeDenied(Exception):
    """目標 site 不在目前情境可用範圍（跨租戶引用或跨 site）→ 403 SITE_SCOPE_DENIED。"""


class AssetNotFound(Exception):
    """asset 不在呼叫端可見範圍 → 404（隱藏存在性）。"""


class VersionConflict(Exception):
    """樂觀鎖版本不符或缺 If-Match → 428（契約把 AGGREGATE_VERSION_CONFLICT 綁 PreconditionRequired）。"""


class AssetCodeConflict(Exception):
    """asset_code 於租戶內重複（唯一索引）→ 409 Conflict。"""


def is_uuid(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


@dataclass(frozen=True)
class Asset:
    id: str
    site_id: str
    asset_code: str
    name: str
    asset_type: str
    home_zone_id: Optional[str]
    criticality: str
    status: str
    row_version: int

    def to_contract(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "id": self.id,
            "site_id": self.site_id,
            "asset_code": self.asset_code,
            "name": self.name,
            "asset_type": self.asset_type,
            "criticality": self.criticality,
            "status": self.status,
            "row_version": self.row_version,
        }
        if self.home_zone_id is not None:
            out["home_zone_id"] = self.home_zone_id
        return out

    def to_detail_contract(self) -> Dict[str, Any]:
        # AssetDetail = Asset + bindings[]（必填）。本輪無綁定（T06 未做）＝空陣列；
        # latest_position 為契約可選欄位，無定位資料時省略（T08 未做）。
        out = self.to_contract()
        out["bindings"] = []
        return out


@dataclass(frozen=True)
class CreateAssetData:
    site_id: str
    asset_code: str
    name: str
    asset_type: str
    home_zone_id: Optional[str]
    criticality: str


def _require_str(body: Dict[str, Any], key: str) -> str:
    v = body.get(key)
    if not isinstance(v, str) or v == "":
        raise ValidationError("%s 必須是非空字串" % key)
    return v


def validate_create(body: Any) -> CreateAssetData:
    if not isinstance(body, dict):
        raise ValidationError("request body 必須是 JSON 物件")
    extra = set(body.keys()) - _CREATE_ALLOWED
    if extra:
        raise ValidationError("不允許的欄位: %s" % ",".join(sorted(extra)))
    site_id = _require_str(body, "site_id")
    if not is_uuid(site_id):
        raise ValidationError("site_id 必須是 UUID")
    asset_code = _require_str(body, "asset_code")
    if not _CODE_RE.match(asset_code):
        raise ValidationError("asset_code 須符 ^[A-Za-z0-9_.-]{1,64}$")
    name = _require_str(body, "name")
    if len(name) > 120:
        raise ValidationError("name 長度須 1..120")
    asset_type = _require_str(body, "asset_type")
    if asset_type not in ASSET_TYPES:
        raise ValidationError("asset_type 不在列舉")
    criticality = body.get("criticality")
    if criticality is None:
        criticality = "normal"
    if criticality not in CRITICALITIES:
        raise ValidationError("criticality 不在列舉")
    home_zone_id = body.get("home_zone_id")
    if home_zone_id is not None and not is_uuid(home_zone_id):
        raise ValidationError("home_zone_id 必須是 UUID 或 null")
    return CreateAssetData(site_id, asset_code, name, asset_type, home_zone_id, criticality)


def validate_update(body: Any) -> Dict[str, Any]:
    if not isinstance(body, dict):
        raise ValidationError("request body 必須是 JSON 物件")
    extra = set(body.keys()) - _UPDATE_ALLOWED
    if extra:
        raise ValidationError("不允許的欄位: %s" % ",".join(sorted(extra)))
    if not body:
        raise ValidationError("至少需提供一個可更新欄位（minProperties=1）")
    changes: Dict[str, Any] = {}
    if "name" in body:
        v = body["name"]
        if not isinstance(v, str) or not (1 <= len(v) <= 120):
            raise ValidationError("name 長度須 1..120")
        changes["name"] = v
    if "home_zone_id" in body:
        v = body["home_zone_id"]
        if v is not None and not is_uuid(v):
            raise ValidationError("home_zone_id 必須是 UUID 或 null")
        changes["home_zone_id"] = v
    if "criticality" in body:
        v = body["criticality"]
        if v not in CRITICALITIES:
            raise ValidationError("criticality 不在列舉")
        changes["criticality"] = v
    if "status" in body:
        v = body["status"]
        if v not in STATUSES:
            raise ValidationError("status 不在列舉")
        changes["status"] = v
    return changes


def parse_if_match(raw: Optional[str]) -> Optional[int]:
    """If-Match quoted ETag（例如 \"3\"）→ row_version int；缺或格式不符回 None。"""
    if not raw:
        return None
    m = _IFMATCH_RE.match(raw.strip())
    if not m:
        return None
    return int(m.group(1))
