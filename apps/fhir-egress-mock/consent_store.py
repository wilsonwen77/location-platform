"""OP-2 Phase 1 Slice B — 同意記錄儲存庫（in-memory、本機 mock）。

責任：以 (tenant_id, subject_ref) 為 key、記錄病患同意範圍與有效期。
不碰 DB、不對外、Phase 2 真實系統會替換成授權的 Consent FHIR 資源查詢。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Final


@dataclass(frozen=True)
class ConsentKey:
    """租戶 + 主體的複合鍵。"""

    tenant_id: str
    subject_ref: str


@dataclass(frozen=True)
class ConsentRecord:
    """單筆同意記錄。

    - tenant_id：租戶識別
    - subject_ref：主體 opaque token（例：asset:7b3a…）
    - allowed_event_codes：本同意允許送出的事件碼集合
    - granted_at：同意起始時間（ISO8601 字串、UTC）
    - revoked_at：撤回時間；None 表未撤回
    """

    tenant_id: str
    subject_ref: str
    allowed_event_codes: frozenset[str]
    granted_at: str
    revoked_at: str | None = None


_ISO_SUFFIXES: Final[tuple[str, ...]] = ("Z", "+00:00")


def _parse_iso(ts: str) -> datetime:
    """解析 ISO8601 時間、統一為 UTC。"""
    if ts.endswith("Z"):
        ts = ts[:-1] + "+00:00"
    return datetime.fromisoformat(ts).astimezone(timezone.utc)


class ConsentStore:
    """in-memory 同意記錄儲存。生產環境替換成 DB 或 FHIR Consent 查詢。"""

    def __init__(self) -> None:
        self._records: dict[ConsentKey, ConsentRecord] = {}

    def grant(
        self,
        *,
        tenant_id: str,
        subject_ref: str,
        allowed_event_codes: frozenset[str],
        granted_at: str,
    ) -> ConsentRecord:
        """登記一筆同意記錄。同 (tenant, subject) 會覆蓋（Phase 1 簡化）。"""
        record = ConsentRecord(
            tenant_id=tenant_id,
            subject_ref=subject_ref,
            allowed_event_codes=allowed_event_codes,
            granted_at=granted_at,
        )
        self._records[ConsentKey(tenant_id, subject_ref)] = record
        return record

    def revoke(self, *, tenant_id: str, subject_ref: str, revoked_at: str) -> None:
        """撤回同意（保留記錄、標記 revoked_at）。"""
        key = ConsentKey(tenant_id, subject_ref)
        existing = self._records.get(key)
        if existing is None:
            return
        self._records[key] = ConsentRecord(
            tenant_id=existing.tenant_id,
            subject_ref=existing.subject_ref,
            allowed_event_codes=existing.allowed_event_codes,
            granted_at=existing.granted_at,
            revoked_at=revoked_at,
        )

    def lookup(self, *, tenant_id: str, subject_ref: str) -> ConsentRecord | None:
        return self._records.get(ConsentKey(tenant_id, subject_ref))
