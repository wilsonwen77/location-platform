"""Reusable fail-closed capability guard."""
from __future__ import annotations

from typing import Optional

from .domain import PermissionDenied, validate_capability_code, validate_uuid
from .ports import CapabilityRepository


def require_capability(repo: CapabilityRepository, *, principal_id: str,
                       capability_code: str, site_id: Optional[str]) -> None:
    principal = validate_uuid(principal_id, "principal_id")
    capability = validate_capability_code(capability_code)
    site = validate_uuid(site_id, "site_id") if site_id is not None else None
    if not repo.has_capability(principal, capability, site):
        raise PermissionDenied(capability)

