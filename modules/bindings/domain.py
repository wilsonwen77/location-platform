"""bindings 領域模型：識別碼正規化＋HMAC-SHA-256 查找雜湊、綁定規則驗證、領域例外。

純標準庫（hmac/hashlib/re/uuid/dataclasses），不依賴 fastapi/sqlalchemy，供 application/adapter
共用與單元測試。對齊資料字典 §4.3（device_identifiers）與 §4.4（asset_device_bindings）。

鐵則（承接 T04／意圖卡）：
- request 絕不攜帶 tenant；tenant/installation 由 DB 情境函式寫入（見 adapter，T06C）。
- 識別碼查找雜湊＝HMAC-SHA-256，金鑰由呼叫端注入（lookup_hash 的 key 參數），domain 不內嵌金鑰。
- 正規化決定論：等價輸入（大小寫／分隔符）→ 同正規化 → 同雜湊，才能可靠查找。
- 缺省拒絕：識別碼無法解析成 device → IdentifierNotResolvable（不猜、不放行）。
"""
from __future__ import annotations

import hashlib
import hmac
import re
import uuid
from datetime import datetime
from dataclasses import dataclass
from typing import Any, Dict, Optional

# 資料字典 §4.3 / §4.4 完整列舉（表層級）。
IDENTIFIER_TYPES = ("ble_mac", "ble_public_id", "imei", "serial", "app_instance", "uwb_eui")
BINDING_ROLES = ("primary_tag", "companion_mobile", "tracker", "gateway_owner")
BIND_METHODS = ("manual", "qr", "nfc", "admin", "import")

# 契約 CreateBindingRequest 的較窄子集（供 T06C HTTP 層收斂用；domain 保留完整表列舉）。
CONTRACT_CREATE_IDENTIFIER_TYPES = ("ble_mac", "ble_public_id", "app_instance", "serial")
CONTRACT_CREATE_BINDING_ROLES = ("primary_tag", "companion_mobile")


# ── 領域例外（對內部呼叫端；bindings 無 HTTP 端點，端點於 T06C）──────────
class ValidationError(Exception):
    """請求結構/值不合法（含識別碼格式、列舉、金鑰缺失）。"""


class IdentifierNotResolvable(Exception):
    """識別碼查找雜湊在可見範圍（RLS）內找不到對應 device＝缺省拒絕（不猜）。"""


class BindingConflict(Exception):
    """同一 device 已有有效 primary_tag（應用層前置檢查或 DB partial unique 兜底）。"""


class BindingNotFound(Exception):
    """binding 不在呼叫端可見範圍（隱藏存在性）。"""


class StatusConflict(Exception):
    """terminate 的原子條件寫入因並發（已解綁/已被改）而失敗＝樂觀鎖衝突。"""


def is_uuid(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


_HEX_SEP = re.compile(r"[\s:\-\.]")
_HEX12 = re.compile(r"^[0-9A-F]{12}$")   # 字典/測試案例 BND-001：canonical 為大寫 12 hex
_HEX16 = re.compile(r"^[0-9A-F]{16}$")
_IMEI = re.compile(r"^[0-9]{15}$")       # ASCII 數字（不接受 Unicode 全形數字）


def normalize_identifier(identifier_type: str, raw: Any) -> str:
    """把原始識別碼正規化為可穩定查找的標準形式；等價輸入→同輸出。

    - ble_mac：去分隔符（: - . 空白）轉大寫，須為 12 個 hex（字典/測試案例 BND-001 canonical）。
    - uwb_eui：去分隔符轉大寫，須為 16 個 hex。
    - imei：去空白與連字號，須為 15 位 ASCII 數字。
    - ble_public_id / serial / app_instance：去前後空白（大小寫保留，可能敏感）。
    不合法格式→ValidationError。
    """
    if identifier_type not in IDENTIFIER_TYPES:
        raise ValidationError("identifier_type 不在列舉: %r" % identifier_type)
    if not isinstance(raw, str) or raw.strip() == "":
        raise ValidationError("identifier_value 必須是非空字串")
    s = raw.strip()
    if identifier_type == "ble_mac":
        n = _HEX_SEP.sub("", s).upper()
        if not _HEX12.match(n):
            raise ValidationError("ble_mac 正規化後須為 12 個 hex（大寫）")
        return n
    if identifier_type == "uwb_eui":
        n = _HEX_SEP.sub("", s).upper()
        if not _HEX16.match(n):
            raise ValidationError("uwb_eui 正規化後須為 16 個 hex（大寫）")
        return n
    if identifier_type == "imei":
        n = re.sub(r"[\s\-]", "", s)
        if not _IMEI.match(n):
            raise ValidationError("imei 正規化後須為 15 位數字")
        return n
    # ble_public_id / serial / app_instance：僅去前後空白。
    return s


def lookup_hash(key: Any, identifier_type: str, raw: Any) -> bytes:
    """回識別碼的查找雜湊＝HMAC-SHA-256(key, normalize(type,raw))；金鑰由呼叫端注入。

    金鑰敏感：不同 key → 不同雜湊；決定論：同 key＋等價輸入 → 同雜湊。
    """
    if not isinstance(key, (bytes, bytearray)) or len(key) == 0:
        raise ValidationError("HMAC 金鑰須為非空 bytes（由呼叫端注入，domain 不內嵌）")
    norm = normalize_identifier(identifier_type, raw)
    return hmac.new(bytes(key), norm.encode("utf-8"), hashlib.sha256).digest()


def display_suffix(identifier_type: str, raw: Any) -> str:
    """UI 只顯示的末碼（取正規化後末 4 碼；長度 ≤ 8 符字典 display_suffix varchar(8)）。"""
    norm = normalize_identifier(identifier_type, raw)
    return norm[-4:]


@dataclass(frozen=True)
class CreateBindingData:
    asset_id: str
    identifier_type: str
    identifier_value: str
    binding_role: str
    bind_method: str


_CREATE_ALLOWED = {"asset_id", "identifier_type", "identifier_value", "binding_role", "bind_method"}


def validate_create_binding(body: Any) -> CreateBindingData:
    """內部 create 綁定請求驗證（對齊契約 CreateBindingRequest 欄位；不含 tenant）。

    domain 以完整表列舉驗 identifier_type/binding_role；HTTP 層（T06C）可再收斂為契約子集。
    """
    if not isinstance(body, dict):
        raise ValidationError("request body 必須是 JSON 物件")
    extra = set(body.keys()) - _CREATE_ALLOWED
    if extra:
        raise ValidationError("不允許的欄位: %s" % ",".join(sorted(extra)))
    asset_id = body.get("asset_id")
    if not is_uuid(asset_id):
        raise ValidationError("asset_id 必須是 UUID")
    identifier_type = body.get("identifier_type")
    if identifier_type not in IDENTIFIER_TYPES:
        raise ValidationError("identifier_type 不在列舉")
    identifier_value = body.get("identifier_value")
    if not isinstance(identifier_value, str) or not (4 <= len(identifier_value) <= 128):
        raise ValidationError("identifier_value 須為 4..128 字串")
    # 以正規化驗證格式（會對 ble_mac/imei 等做嚴格檢查）。
    normalize_identifier(identifier_type, identifier_value)
    binding_role = body.get("binding_role")
    if binding_role not in BINDING_ROLES:
        raise ValidationError("binding_role 不在列舉")
    bind_method = body.get("bind_method")
    if bind_method not in BIND_METHODS:
        raise ValidationError("bind_method 不在列舉")
    return CreateBindingData(
        asset_id=asset_id,
        identifier_type=identifier_type,
        identifier_value=identifier_value,
        binding_role=binding_role,
        bind_method=bind_method,
    )


@dataclass(frozen=True)
class Binding:
    id: str
    asset_id: str
    device_id: str
    binding_role: str
    valid_from: str
    valid_until: Optional[str]
    bind_method: str

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "id": self.id,
            "asset_id": self.asset_id,
            "device_id": self.device_id,
            "binding_role": self.binding_role,
            "valid_from": self.valid_from,
            "bind_method": self.bind_method,
        }
        if self.valid_until is not None:
            out["valid_until"] = self.valid_until
        return out


def requires_unique_active_primary(binding_role: str) -> bool:
    """該角色是否受『同 device 僅一筆有效』規則約束＝primary_tag（§4.4）。"""
    return binding_role == "primary_tag"


def validate_timestamp(value: Any) -> str:
    """驗 valid_from/valid_until 為帶時區的 ISO-8601 timestamp（對齊 timestamptz/UTC 語意）；否則 ValidationError。

    嚴格化（T06C 承接 T06B 殘留）：
    - 拒絕空字串、非字串、無法解析者（如 'not-a-timestamp'）；
    - 拒絕純日期（'2026-07-01'）與無時區（'2026-07-01T00:00:00'）——無時區會依 DB session 時區解讀、語意不定。
    必須帶時區偏移或結尾 Z。
    """
    if not isinstance(value, str) or value.strip() == "":
        raise ValidationError("timestamp 必須是非空字串")
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        raise ValidationError("timestamp 非合法 ISO-8601: %r" % value)
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValidationError("timestamp 須帶時區（tz-aware ISO-8601，拒純日期/無時區）: %r" % value)
    return value
