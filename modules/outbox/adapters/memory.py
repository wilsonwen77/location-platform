"""outbox 測試替身 adapter：純 in-process；對齊 migration 0006 append-only + published_at 單欄 UPDATE。"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Sequence


class InMemoryOutboxRepository:
    """append-only + published_at 單欄 UPDATE 的替身。

    內部以 list[dict] 保存 envelope snapshot（淺複製 Mapping 鍵值）；外部不應取得內部 list 引用。
    """

    def __init__(self) -> None:
        self._rows: List[Dict[str, Any]] = []
        # 對齊 outbox 表 UNIQUE (tenant_id, event_id) 複合鍵：published 索引也以 (tenant_id, event_id) 為 key，
        # 杜絕跨 tenant 相同 event_id 時第二個 mark_published 誤回 False 的語意漂移（Codex R1 Major）。
        self._published: Dict[tuple[str, str], str] = {}

    def append(self, envelope: Mapping) -> None:
        # 凍結 snapshot：淺複製 envelope 自身，_rows 內之物僅以 getitem 讀，不提供寫介面。
        snap: Dict[str, Any] = dict(envelope)
        self._rows.append(snap)

    def iter_unpublished(self, *, installation_id: str, tenant_id: str) -> Sequence[Mapping]:
        out = [r for r in self._rows
               if r.get("installation_id") == installation_id
               and r.get("tenant_id") == tenant_id
               and (tenant_id, str(r.get("event_id"))) not in self._published]
        out.sort(key=lambda r: str(r.get("occurred_at", "")))
        return tuple(out)

    def mark_published(self, *, event_id: str, tenant_id: str, published_at: str) -> bool:
        key = (tenant_id, str(event_id))
        # 找對應 row：(tenant_id, event_id) 雙鍵（對齊 outbox UNIQUE (tenant_id, event_id)）。
        hit = next((r for r in self._rows
                    if str(r.get("event_id")) == key[1] and r.get("tenant_id") == tenant_id), None)
        if hit is None:
            raise KeyError((tenant_id, event_id))
        if key in self._published:
            return False  # idempotent：已發過，不重發
        self._published[key] = str(published_at)
        return True

    # 測試輔助（非 port 契約）
    def published_at(self, event_id: str, *, tenant_id: str | None = None) -> str | None:
        """回傳 (tenant_id, event_id) 的 published_at；向後相容：tenant_id=None 時回「任一 tenant 的首筆命中」。"""
        key_str = str(event_id)
        if tenant_id is not None:
            return self._published.get((tenant_id, key_str))
        for (t, eid), v in self._published.items():
            if eid == key_str:
                return v
        return None

    def row_count(self) -> int:
        return len(self._rows)


class FakeDispatcher:
    """測試用 dispatcher 替身：成功遞送則把 envelope 存入 delivered；可設 fail_on 於匹配 event_id 時擲錯。"""

    def __init__(self, fail_on: set[str] | None = None) -> None:
        self.delivered: List[Dict[str, Any]] = []
        self._fail_on = set(fail_on or ())

    def dispatch(self, envelope: Mapping) -> None:
        eid = str(envelope.get("event_id"))
        if eid in self._fail_on:
            raise RuntimeError(f"FakeDispatcher: simulated failure for {eid}")
        self.delivered.append(dict(envelope))


__all__ = ["InMemoryOutboxRepository", "FakeDispatcher"]
