"""bindings 應用層用例（內部；不對外開 HTTP，端點於 T06C）。

授權與承重：
- tenant 隔離＝T03 FORCE RLS（adapter 的 SQL 在已注入情境的連線上執行）。
- 識別碼→device 解析經 repo（RLS 內），找不到→IdentifierNotResolvable（缺省拒絕、不猜）。
- 同 device 有效 primary_tag 僅一筆：應用層前置檢查（has_active_primary_tag）＋DB partial unique 兜底，
  兩者任一命中→BindingConflict（兜底承重：即使前置檢查因並發漏判，DB 仍擋）。
- 解綁＝填 valid_until 的原子條件寫入；並發已解綁→StatusConflict；不可見→BindingNotFound。
HMAC 查找金鑰由呼叫端注入（create_binding 的 key 參數），本層與 domain 均不內嵌金鑰。
本層不接受、也不讀取任何租戶識別；一切經情境與 RLS。
"""
from __future__ import annotations

from typing import List

from .domain import (
    Binding,
    BindingConflict,
    BindingNotFound,
    CreateBindingData,
    IdentifierNotResolvable,
    StatusConflict,
    is_uuid,
    lookup_hash,
    requires_unique_active_primary,
    validate_create_binding,
    validate_timestamp,
)
from .ports import BindingRepository


def create_binding(repo: BindingRepository, hmac_key: bytes, body: object) -> Binding:
    """建立綁定：驗證→以注入金鑰算識別碼查找雜湊→RLS 內解析 device→規則→寫入。

    識別碼無法解析→IdentifierNotResolvable；同 device 已有有效 primary_tag→BindingConflict
    （應用層前置或 DB partial unique 兜底）。
    """
    data: CreateBindingData = validate_create_binding(body)
    digest = lookup_hash(hmac_key, data.identifier_type, data.identifier_value)
    device_id = repo.resolve_device_id_by_identifier(digest, data.identifier_type)
    if device_id is None:
        raise IdentifierNotResolvable()
    if requires_unique_active_primary(data.binding_role) and repo.has_active_primary_tag(device_id):
        raise BindingConflict()
    # DB partial unique 為最終兜底：即使前置檢查因並發漏判，adapter 會把 23505 轉 BindingConflict。
    return repo.create_binding(device_id, data)


def get_binding(repo: BindingRepository, binding_id: str) -> Binding:
    if not is_uuid(binding_id):
        raise BindingNotFound()
    b = repo.get_binding(binding_id)
    if b is None:
        raise BindingNotFound()
    return b


def list_bindings_for_asset(repo: BindingRepository, asset_id: str) -> List[Binding]:
    if not is_uuid(asset_id):
        raise BindingNotFound()
    return repo.list_bindings_for_asset(asset_id)


def terminate_binding(repo: BindingRepository, binding_id: str, valid_until: str) -> Binding:
    """解綁＝以原子條件寫入填 valid_until（不刪）。

    binding 不可見→BindingNotFound；並發已解綁（conflict）→StatusConflict；
    僅明確 'updated' 且帶回 Binding 才算成功，其餘（含未知 outcome）一律 fail-closed。
    """
    if not is_uuid(binding_id):
        raise BindingNotFound()
    validate_timestamp(valid_until)  # 非合法 ISO-8601 timestamp → ValidationError（不交給 repo）
    outcome, updated = repo.terminate_binding(binding_id, valid_until)
    if outcome == "updated" and updated is not None:
        return updated
    if outcome == "conflict":
        raise StatusConflict()
    if outcome == "not_found":
        raise BindingNotFound()
    raise RuntimeError("terminate_binding 回傳未知 outcome: %r（fail-closed，不視為成功）" % outcome)
