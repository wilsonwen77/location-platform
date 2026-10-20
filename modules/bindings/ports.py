"""bindings 對外 port 介面。

跨模組一律經此 port；不直接改別模組的表。tenant/installation 由 adapter 以 DB 情境函式寫入，
不經任何方法參數傳入（承接 T04：不採信 request body 的租戶/站點）。真機 adapter 於 T06C/T07 實作。
"""
from __future__ import annotations

from typing import List, Optional, Protocol, Tuple

from .domain import Binding, CreateBindingData


class BindingRepository(Protocol):
    def resolve_device_id_by_identifier(self, lookup_hash: bytes, identifier_type: str) -> Optional[str]:
        """以查找雜湊＋型別在目前情境（RLS）內找有效識別碼對應的 device_id；
        找不到→None（application 轉 IdentifierNotResolvable）。真機為
        `SELECT device_id FROM device_identifiers WHERE identifier_type=? AND normalized_value_hash=?
         AND (valid_until IS NULL OR valid_until > now())`（RLS 僅見同租戶）。"""
        ...

    def has_active_primary_tag(self, device_id: str) -> bool:
        """該 device 目前是否已有有效（valid_until IS NULL）的 primary_tag 綁定（應用層前置檢查）。"""
        ...

    def create_binding(self, device_id: str, data: CreateBindingData) -> Binding:
        """以 DB 情境的 tenant/installation 寫入綁定；跨租戶 asset/device→23503、
        同 device 第二筆有效 primary_tag→partial unique 23505，均由 adapter 轉領域例外
        （ScopeDenied / BindingConflict）。"""
        ...

    def get_binding(self, binding_id: str) -> Optional[Binding]:
        ...

    def terminate_binding(self, binding_id: str, valid_until: str) -> Tuple[str, Optional[Binding]]:
        """原子條件寫入：僅當綁定目前有效（valid_until IS NULL）時才填入 valid_until（解綁，不刪）。
        真機為單句 `UPDATE asset_device_bindings SET valid_until=? WHERE id=? AND valid_until IS NULL`。
        回 (outcome, binding)：outcome ∈ {'updated','conflict','not_found'}；
        'conflict'＝已被解綁（valid_until 已非 NULL）、'not_found'＝不在可見範圍（RLS/不存在）。"""
        ...

    def list_bindings_for_asset(self, asset_id: str) -> List[Binding]:
        ...
