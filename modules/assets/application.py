"""assets 應用層用例：list / create / get / update。

授權與承重：
- tenant 隔離＝T03 FORCE RLS（adapter 的 SQL 在已注入情境的連線上執行）。
- site scope＝呼叫端在 query/body 指定的 site_id 必須落在目前情境允許範圍（repo.site_in_scope）；
  否則 ScopeDenied（403）。這是「site 由情境決定、不採信 request」的承重點。
- 跨租戶引用（site 屬他租戶）由複合 FK 擋，adapter 轉 ScopeDenied。
本層不接受、也不讀取任何租戶識別；一切經情境與 RLS。
"""
from __future__ import annotations

import base64
import binascii
from typing import Any, Dict, Optional

from .domain import (
    Asset,
    AssetNotFound,
    ScopeDenied,
    ValidationError,
    VersionConflict,
    is_uuid,
    parse_if_match,
    validate_create,
    validate_update,
    ASSET_TYPES,
)
from .ports import AssetRepository

MAX_LIMIT = 200
DEFAULT_LIMIT = 50
MAX_CURSOR_LEN = 512  # 契約 cursor maxLength=512


def _encode_cursor(asset_id: str) -> str:
    return base64.urlsafe_b64encode(asset_id.encode("ascii")).decode("ascii")


def _decode_cursor(cursor: Optional[str]) -> Optional[str]:
    if cursor is None or cursor == "":
        return None
    # 契約 maxLength=512；payload 須為 UUID；並以 canonical round-trip（重新編碼需與原 cursor 完全相同）
    # 嚴格把關——拒尾端換行、開頭/內嵌/多餘 padding 等非 canonical 編碼（非 SQL 注入面，是格式完整性）。
    if len(cursor) > MAX_CURSOR_LEN:
        raise ValidationError("cursor 格式不合法")
    try:
        decoded = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("ascii")
    except (binascii.Error, ValueError, UnicodeError):
        raise ValidationError("cursor 格式不合法")
    if not is_uuid(decoded) or _encode_cursor(decoded) != cursor:
        raise ValidationError("cursor 格式不合法")
    return decoded


def list_assets(repo: AssetRepository, *, site_id: str, status: Optional[str],
                asset_type: Optional[str], cursor: Optional[str], limit: int) -> Dict[str, Any]:
    if not is_uuid(site_id):
        raise ValidationError("site_id 必須是 UUID")
    if not repo.site_in_scope(site_id):
        raise ScopeDenied()
    if asset_type is not None and asset_type not in ASSET_TYPES:
        raise ValidationError("asset_type 不在列舉")
    after_id = _decode_cursor(cursor)
    rows = repo.list_assets(site_id=site_id, status=status, asset_type=asset_type, after_id=after_id, limit=limit + 1)
    more = len(rows) > limit
    items = rows[:limit]
    page: Dict[str, Any] = {"items": [a.to_contract() for a in items]}
    if more:
        page["next_cursor"] = _encode_cursor(items[-1].id)
    return page


def create_asset(repo: AssetRepository, body: Any) -> Asset:
    data = validate_create(body)
    if not repo.site_in_scope(data.site_id):
        raise ScopeDenied()
    # 跨租戶 site（site_in_scope 在租戶內全站時為 True）由複合 FK 於 adapter 轉 ScopeDenied。
    return repo.create_asset(data)


def get_asset(repo: AssetRepository, asset_id: str) -> Asset:
    if not is_uuid(asset_id):
        raise AssetNotFound()
    a = repo.get_asset(asset_id)
    if a is None:
        raise AssetNotFound()
    return a


def update_asset(repo: AssetRepository, asset_id: str, if_match: Optional[str], body: Any) -> Asset:
    expected = parse_if_match(if_match)
    if expected is None:
        raise VersionConflict()  # 缺/畸形 If-Match → 428（契約 PreconditionRequired）
    changes = validate_update(body)
    if not is_uuid(asset_id):
        raise AssetNotFound()
    outcome, asset = repo.update_asset(asset_id, expected, changes)
    if outcome == "not_found":
        raise AssetNotFound()
    if outcome == "version_conflict":
        raise VersionConflict()
    assert asset is not None
    return asset
