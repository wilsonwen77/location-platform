"""audit 對外 port 介面（PLATFORM-T13 publisher wiring）。跨模組只經此 port；不直接改別人的表。"""
from __future__ import annotations

from typing import Optional, Protocol, Sequence

from .domain import AuditEntry


class AuditRepository(Protocol):
    """append-only 稽核資料來源抽象。對齊 migration 0006 的 audit_log append-only 語意：
    - append(entry)：僅 INSERT；絕不允許實作變更已存在的 entry（實作層可倚賴 DB trigger 擋 UPDATE/DELETE）。
    - latest(installation_id, tenant_id)：回該 (tenant, installation) scope 的鏈尾 AuditEntry 或 None（空鏈）。
    - iter_scope(installation_id, tenant_id)：以插入順序回傳整段 scope 鏈（供 verify_chain 驗證）。
    實作必須保證 (tenant_id, installation_id) 之 RLS 情境隔離；跨租戶讀寫由 DB 邊界承擔。
    """

    def append(self, entry: AuditEntry) -> None: ...

    def latest(self, *, installation_id: str, tenant_id: str) -> Optional[AuditEntry]: ...

    def iter_scope(self, *, installation_id: str, tenant_id: str) -> Sequence[AuditEntry]: ...
