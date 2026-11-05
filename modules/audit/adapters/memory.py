"""audit 測試替身 adapter：純 in-process、append-only；供單元測試注入，不接 DB。"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from ..domain import AuditEntry
from ..ports import AuditRepository


class InMemoryAuditRepository(AuditRepository):
    """以 (installation_id, tenant_id) 為 key 的 append-only 替身。

    - append：僅追加；凡呼叫 append 對同一 entry_hash 重複追加亦不去重（由 domain / DB 唯一鍵把關）。
    - latest：回該 scope 最後一筆 entry。
    - iter_scope：回該 scope 完整插入順序序列。
    禁止外部操作其內部 list（本型別不提供 remove / replace / update）；測試若要竄改須走 domain assertion 入口。
    """

    def __init__(self) -> None:
        self._scopes: Dict[Tuple[str, str], List[AuditEntry]] = {}

    def append(self, entry: AuditEntry) -> None:
        if type(entry) is not AuditEntry:
            raise TypeError("append 僅接受正宗 AuditEntry（domain 類別性根治）")
        key = (entry.installation_id, entry.tenant_id)
        self._scopes.setdefault(key, []).append(entry)

    def latest(self, *, installation_id: str, tenant_id: str) -> Optional[AuditEntry]:
        scope = self._scopes.get((installation_id, tenant_id))
        return scope[-1] if scope else None

    def iter_scope(self, *, installation_id: str, tenant_id: str) -> Sequence[AuditEntry]:
        return tuple(self._scopes.get((installation_id, tenant_id), ()))


__all__ = ["InMemoryAuditRepository"]
