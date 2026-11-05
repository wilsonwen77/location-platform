"""audit 應用層用例（PLATFORM-T13 publisher wiring）。

單一 use-case：`append_action` —— 把一筆動作紀錄經 domain（mask → hash-chain）append 到 repository。
應用層只依賴 domain 的 build_audit_entry / AuditEntry 與 ports.AuditRepository，不碰 DB、不碰 HTTP。
"""
from __future__ import annotations

from typing import Mapping, Optional

from .domain import AuditEntry, build_audit_entry
from .ports import AuditRepository


def append_action(repo: AuditRepository, *, installation_id: str, tenant_id: str,
                  action: str, resource_type: str, occurred_at: str,
                  actor_id: Optional[str] = None, actor_kind: str = "principal",
                  resource_id: Optional[str] = None,
                  detail: Optional[Mapping] = None) -> AuditEntry:
    """對 (installation_id, tenant_id) scope 讀取鏈尾 → 由 domain 建新 entry（mask + hash-chain） → repo.append。
    domain 擲 AuditValidationError 時直接向上拋；repo.append 失敗（append-only trigger 擋）亦向上拋。
    """
    prev = repo.latest(installation_id=installation_id, tenant_id=tenant_id)
    prev_hash = prev.entry_hash if prev is not None else None
    entry = build_audit_entry(
        prev_hash=prev_hash,
        installation_id=installation_id,
        tenant_id=tenant_id,
        actor_id=actor_id,
        actor_kind=actor_kind,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        occurred_at=occurred_at,
        detail=detail,
    )
    repo.append(entry)
    return entry


__all__ = ["append_action"]
