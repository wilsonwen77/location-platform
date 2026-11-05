"""outbox 對外 port 介面（PLATFORM-T13 publisher wiring）。跨模組只經此 port。"""
from __future__ import annotations

from typing import Mapping, Protocol, Sequence


class OutboxRepository(Protocol):
    """對齊 migration 0006 outbox 表：append-only + published_at 單欄 UPDATE。

    - append(envelope)：INSERT 一筆事件 envelope；envelope 已由 domain.build_envelope 建構並驗證。
    - iter_unpublished(installation_id, tenant_id)：依 occurred_at ASC 回未發（published_at IS NULL）序列。
    - mark_published(event_id, tenant_id, published_at)：對 (tenant_id, event_id) 列將 published_at 從 NULL
      更新為 published_at；若已非 NULL（idempotent）實作應回傳 False；若列不存在應擲 KeyError。
    """

    def append(self, envelope: Mapping) -> None: ...

    def iter_unpublished(self, *, installation_id: str, tenant_id: str) -> Sequence[Mapping]: ...

    def mark_published(self, *, event_id: str, tenant_id: str, published_at: str) -> bool: ...


class ExternalDispatcher(Protocol):
    """對外 dispatcher 抽象。本輪僅供測試替身；真實 HTTP / Webhook / FHIR adapter 另卡。

    dispatch(envelope) 在成功發送後回傳；失敗以 Exception 擲出，publisher 不會 mark_published。
    """

    def dispatch(self, envelope: Mapping) -> None: ...
