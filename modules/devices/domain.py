"""devices 領域模型：Device 實體、建立請求驗證、capability 有效性解析、領域例外。

純標準庫（re/uuid/dataclasses），不依賴 fastapi/sqlalchemy，供 application/adapter 共用與單元測試。
對齊資料字典 §4.2（devices）與 §1（device_capabilities，0003）。devices 不對外開 HTTP（契約無 Base_Device）。

鐵則（承接 T04、意圖卡）：
- request 絕不攜帶 tenant；tenant/installation 由 DB 情境函式寫入（見 adapter）。
- capability 不由型號猜；**缺省＝停用**：只有顯式 status='verified' 且 valid_to IS NULL 才算啟用，
  其餘（unknown/reported/disabled/無列/已失效）一律停用（安全推論）。
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Optional, Set

# 資料字典 §4.2
DEVICE_TYPES = (
    "mobile", "ble_tag", "ble_gateway", "wifi_gateway",
    "uwb_tag", "uwb_anchor", "cellular_tracker", "simulator",
)
DEVICE_STATUSES = ("provisioning", "active", "offline", "revoked", "retired")
# device_capabilities.status（0003）
CAP_STATUSES = ("reported", "verified", "disabled", "unknown")

# device 狀態機（允許的轉移）；retired 為終態；revoked 只能進 retired。
DEVICE_STATUS_TRANSITIONS = {
    "provisioning": frozenset({"active", "revoked", "retired"}),
    "active": frozenset({"offline", "revoked", "retired"}),
    "offline": frozenset({"active", "revoked", "retired"}),
    "revoked": frozenset({"retired"}),
    "retired": frozenset(),
}

_CODE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")

_CREATE_ALLOWED = {"site_id", "device_code", "device_type", "hardware_model",
                   "hardware_rev", "firmware_version", "identity_key_id"}


# ── 領域例外（對內部呼叫端；devices 無 HTTP 端點）──────────────────
class ValidationError(Exception):
    """請求結構/值不合法。"""


class ScopeDenied(Exception):
    """目標 site 不在目前情境可用範圍（跨租戶/跨 site）。"""


class DeviceNotFound(Exception):
    """device 不在呼叫端可見範圍（隱藏存在性）。"""


class DeviceCodeConflict(Exception):
    """device_code 於租戶內重複（唯一索引）→ 衝突。"""


class InvalidStatusTransition(Exception):
    """device 狀態轉移不被狀態機允許。"""


class StatusConflict(Exception):
    """狀態轉移的條件寫入因並發變更而失敗（expected_status 不符）＝樂觀鎖衝突。"""


def is_uuid(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


@dataclass(frozen=True)
class Device:
    id: str
    site_id: str
    device_code: str
    device_type: str
    status: str
    hardware_model: Optional[str]
    hardware_rev: Optional[str]
    firmware_version: Optional[str]
    identity_key_id: Optional[str]
    row_version: int

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "id": self.id,
            "site_id": self.site_id,
            "device_code": self.device_code,
            "device_type": self.device_type,
            "status": self.status,
            "row_version": self.row_version,
        }
        for k in ("hardware_model", "hardware_rev", "firmware_version", "identity_key_id"):
            v = getattr(self, k)
            if v is not None:
                out[k] = v
        return out


@dataclass(frozen=True)
class CreateDeviceData:
    site_id: str
    device_code: str
    device_type: str
    hardware_model: Optional[str]
    hardware_rev: Optional[str]
    firmware_version: Optional[str]
    identity_key_id: Optional[str]


def _require_str(body: Dict[str, Any], key: str) -> str:
    v = body.get(key)
    if not isinstance(v, str) or v == "":
        raise ValidationError("%s 必須是非空字串" % key)
    return v


def _opt_str(body: Dict[str, Any], key: str, maxlen: int) -> Optional[str]:
    v = body.get(key)
    if v is None:
        return None
    if not isinstance(v, str) or not (1 <= len(v) <= maxlen):
        raise ValidationError("%s 須為 1..%d 字串或 null" % (key, maxlen))
    return v


def validate_create_device(body: Any) -> CreateDeviceData:
    """內部 create 請求驗證。不含 tenant（由情境決定）；asset_id 過渡欄不由此建立。"""
    if not isinstance(body, dict):
        raise ValidationError("request body 必須是 JSON 物件")
    extra = set(body.keys()) - _CREATE_ALLOWED
    if extra:
        raise ValidationError("不允許的欄位: %s" % ",".join(sorted(extra)))
    site_id = _require_str(body, "site_id")
    if not is_uuid(site_id):
        raise ValidationError("site_id 必須是 UUID")
    device_code = _require_str(body, "device_code")
    if not _CODE_RE.match(device_code):
        raise ValidationError("device_code 須符 ^[A-Za-z0-9_.-]{1,64}$")
    device_type = _require_str(body, "device_type")
    if device_type not in DEVICE_TYPES:
        raise ValidationError("device_type 不在列舉")
    return CreateDeviceData(
        site_id=site_id,
        device_code=device_code,
        device_type=device_type,
        hardware_model=_opt_str(body, "hardware_model", 80),
        hardware_rev=_opt_str(body, "hardware_rev", 32),
        firmware_version=_opt_str(body, "firmware_version", 32),
        identity_key_id=_opt_str(body, "identity_key_id", 128),
    )


@dataclass(frozen=True)
class CapabilityRecord:
    """device_capabilities 一列的解析所需欄位（0003）。valid_to=None 代表目前有效。"""
    capability_code: str
    status: str
    valid_to: Optional[str]


def resolve_effective_capabilities(records: Iterable[CapabilityRecord]) -> Set[str]:
    """回傳「有效啟用」的 capability_code 集合。

    鐵則＝缺省停用：只有顯式 status='verified' 且 valid_to IS NULL 才算啟用；
    其餘（unknown/reported/disabled/無列/已失效）一律停用。能力不由型號猜。
    正式介面不提供任何「放寬缺省」開關（避免被誤用啟用未驗證能力）；
    承重由測試以『故意改壞缺省會讓正常斷言轉紅』證明（見 verify_devices_domain.py）。
    """
    enabled: Set[str] = set()
    for r in records:
        if r.status == "verified" and r.valid_to is None:
            enabled.add(r.capability_code)
    return enabled


def validate_status_transition(current: str, new: str) -> str:
    """驗 device 狀態轉移是否被狀態機允許；允許回 new，否則 InvalidStatusTransition。

    current/new 須為合法 DEVICE_STATUSES；retired 為終態；不允許原地自轉（需實際變更）。
    """
    if current not in DEVICE_STATUSES:
        raise InvalidStatusTransition("目前狀態不合法: %r" % current)
    if new not in DEVICE_STATUSES:
        raise InvalidStatusTransition("目標狀態不合法: %r" % new)
    if new not in DEVICE_STATUS_TRANSITIONS[current]:
        raise InvalidStatusTransition("不允許的狀態轉移: %s → %s" % (current, new))
    return new
