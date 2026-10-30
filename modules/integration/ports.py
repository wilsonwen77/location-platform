"""integration 對外 port 介面（PLATFORM-FHIR-EGRESS-GATEWAY）。跨模組只經此 port；不直接改別人的表。"""
from __future__ import annotations

from typing import Protocol


class EgressConsentStore(Protocol):
    def egress_consent_active(self, scope: str) -> bool:
        """當前租戶（RLS 情境）是否對該 scope 具 active 的對外同意；fail-closed：無 active 列→False。"""
        ...
