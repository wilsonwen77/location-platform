"""devices 應用層用例（內部；不對外開 HTTP）：create / get / 有效能力解析。

授權與承重：
- tenant 隔離＝T03 FORCE RLS（adapter 的 SQL 在已注入情境的連線上執行）。
- site scope＝呼叫端指定的 site_id 必須落在目前情境允許範圍（repo.site_in_scope），否則 ScopeDenied。
- 跨租戶引用（site/device 屬他租戶）由複合 FK 擋，adapter 轉領域例外。
- capability 有效性＝缺省停用（domain.resolve_effective_capabilities），能力不由型號猜。
本層不接受、也不讀取任何租戶識別；一切經情境與 RLS。
"""
from __future__ import annotations

from typing import Set

from .domain import (
    DEVICE_STATUSES,
    Device,
    DeviceNotFound,
    ScopeDenied,
    StatusConflict,
    ValidationError,
    is_uuid,
    resolve_effective_capabilities,
    validate_create_device,
    validate_status_transition,
)
from .ports import DeviceRepository


def create_device(repo: DeviceRepository, body: object) -> Device:
    data = validate_create_device(body)
    if not repo.site_in_scope(data.site_id):
        raise ScopeDenied()
    return repo.create_device(data)


def get_device(repo: DeviceRepository, device_id: str) -> Device:
    if not is_uuid(device_id):
        raise DeviceNotFound()
    dev = repo.get_device(device_id)
    if dev is None:
        raise DeviceNotFound()
    return dev


def get_effective_capabilities(repo: DeviceRepository, device_id: str) -> Set[str]:
    """回該 device 目前「啟用」的能力集；缺省停用（未顯式 verified 一律不啟用）。

    device 不在可見範圍（RLS/不存在）→ DeviceNotFound（隱藏存在性）。
    """
    if not is_uuid(device_id):
        raise DeviceNotFound()
    dev = repo.get_device(device_id)
    if dev is None:
        raise DeviceNotFound()
    records = repo.list_capability_records(device_id)
    return resolve_effective_capabilities(records)


def transition_device_status(repo: DeviceRepository, device_id: str, new_status: str) -> Device:
    """內部狀態轉移：provisioning/active/offline/revoked/retired 之間依狀態機轉移。

    new_status 不合法→ValidationError；device 不可見→DeviceNotFound；
    轉移不被狀態機允許→domain.InvalidStatusTransition（由呼叫端映射）。
    tenant/site 不經參數，一切由情境與 RLS（repo 在已注入情境連線上執行）。
    """
    if new_status not in DEVICE_STATUSES:
        raise ValidationError("status 不在列舉")
    if not is_uuid(device_id):
        raise DeviceNotFound()
    dev = repo.get_device(device_id)
    if dev is None:
        raise DeviceNotFound()
    validate_status_transition(dev.status, new_status)  # 不允許→InvalidStatusTransition
    # 原子條件寫入：以剛讀到的 dev.status 當 expected，交給 repo 做單句條件 UPDATE。
    # 若讀取後被並發改掉（expected 不符）→ 'conflict'（不寫出依過期狀態的非法轉移）。
    outcome, updated = repo.update_device_status(device_id, dev.status, new_status)
    # fail-closed：只有明確 'updated' 且帶回 Device 才算成功；其餘（含未知 outcome 附帶 Device）一律不放行。
    if outcome == "updated" and updated is not None:
        return updated
    if outcome == "conflict":
        raise StatusConflict()
    if outcome == "not_found":
        raise DeviceNotFound()
    raise RuntimeError("update_device_status 回傳未知 outcome: %r（fail-closed，不視為成功）" % outcome)
