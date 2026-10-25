"""Ports for runtime capability checks."""
from __future__ import annotations

from typing import Optional, Protocol


class CapabilityRepository(Protocol):
    def has_capability(self, principal_id: str, capability_code: str,
                       site_id: Optional[str]) -> bool:
        ...

