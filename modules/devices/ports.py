"""devices 對外 port 介面。

跨模組一律經此 port；不直接改別模組的表。tenant/installation 由 adapter 以 DB 情境函式寫入，
不經任何方法參數傳入（承接 T04：不採信 request body 的租戶/站點）。
"""
from __future__ import annotations

from typing import List, Optional, Protocol, Tuple

from .domain import CapabilityRecord, CreateDeviceData, Device


class DeviceRepository(Protocol):
    def site_in_scope(self, site_id: str) -> bool:
        """目標 site 是否落在目前情境允許範圍（跨租戶 site 由複合 FK 於 adapter 轉 ScopeDenied）。"""
        ...

    def create_device(self, data: CreateDeviceData) -> Device:
        """以 DB 情境的 tenant/installation 寫入；跨租戶 site→23503、重複 device_code→23505 轉領域例外。"""
        ...

    def get_device(self, device_id: str) -> Optional[Device]:
        ...

    def list_capability_records(self, device_id: str) -> List[CapabilityRecord]:
        """回該 device 的 device_capabilities 列（供缺省停用解析）；RLS 僅見同租戶。"""
        ...

    def update_device_status(
        self, device_id: str, expected_status: str, new_status: str
    ) -> Tuple[str, Optional[Device]]:
        """原子條件寫入：僅當 device 目前狀態＝expected_status 時才改為 new_status
        （真機實作為單句 `UPDATE ... SET status=new WHERE id=? AND status=expected`，
        避免「讀取-驗證-寫入」之間並發變更造成依過期狀態寫出非法轉移）。
        回 (outcome, device)：outcome ∈ {'updated','conflict','not_found'}；
        'conflict'＝並發改過（expected 不符）、'not_found'＝不在可見範圍（RLS/不存在）。
        狀態機合法性已於 application 以 expected_status 驗過。"""
        ...
