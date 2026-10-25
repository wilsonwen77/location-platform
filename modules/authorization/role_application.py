"""角色管理用例；每個動作都在後端重新做 capability 與 scope 判斷。"""
from __future__ import annotations

import hashlib
import json

from .application import require_capability
from .role_domain import (
    ContentHashMismatch, InvalidTransition, PermissionDenied, RevisionNotFound,
    SeparationOfDutyViolation, ValidationError, parse_if_match,
    validate_assignment, validate_idempotency_key, validate_role_create,
)


def _site_id(row: dict) -> str | None:
    scope = row.get("scope") or {}
    return scope.get("id") if scope.get("type") == "site" else None


def list_templates(repo, *, principal_id: str, site_id: str | None) -> dict:
    require_capability(repo, principal_id=principal_id,
                       capability_code="authorization.role.read", site_id=site_id)
    return {"items": repo.list_templates()}


def create_revision(repo, *, principal_id: str, current_tenant_id: str,
                    body: object, idempotency_key: object) -> dict:
    key = validate_idempotency_key(idempotency_key)
    values = validate_role_create(body, current_tenant_id)
    site_id = _site_id(values)
    require_capability(repo, principal_id=principal_id,
                       capability_code="authorization.role.manage", site_id=site_id)
    owned = repo.capabilities_for_principal(principal_id, site_id)
    missing = sorted(set(values["capabilities"]) - owned)
    if missing:
        raise PermissionDenied("不得轉授自己沒有的 capability: " + ", ".join(missing))
    values["actor_id"] = principal_id
    request_hash = hashlib.sha256((values["content_hash"] + ":" + principal_id).encode()).hexdigest()
    return repo.create_revision(values, key, request_hash)


def preview_revision(repo, *, principal_id: str, revision_id: str) -> dict:
    row = repo.get_revision(revision_id)
    if row is None:
        raise RevisionNotFound(revision_id)
    require_capability(repo, principal_id=principal_id,
                       capability_code="authorization.role.manage", site_id=_site_id(row))
    if row["status"] not in {"DRAFT", "IMPACT_PREVIEW", "PENDING_APPROVAL"}:
        raise InvalidTransition("目前狀態不可重新預覽")
    old = repo.active_capabilities(row["role_code"])
    new = set(row["capabilities"])
    added, removed = sorted(new - old), sorted(old - new)
    conflicts = []
    if row.get("template_code") == "tenant_admin" and row.get("scope", {}).get("type") != "tenant":
        conflicts.append("TENANT_ADMIN_REQUIRES_TENANT_SCOPE")
    status = "VALIDATION_FAILED" if conflicts else ("PENDING_APPROVAL" if added else "IMPACT_PREVIEW")
    saved = repo.save_preview(revision_id, status)
    return {
        **saved, "added_capabilities": added, "removed_capabilities": removed,
        "affected_users": repo.affected_users(row["role_code"]), "conflicts": conflicts,
    }


def approve_revision(repo, *, principal_id: str, revision_id: str,
                     content_hash: object, reason: object) -> dict:
    row = repo.get_revision(revision_id)
    if row is None:
        raise RevisionNotFound(revision_id)
    require_capability(repo, principal_id=principal_id,
                       capability_code="authorization.role.approve", site_id=_site_id(row))
    if row["status"] != "PENDING_APPROVAL":
        raise InvalidTransition("只有待核准的升權版本可以核准")
    if principal_id == row["proposed_by"]:
        raise SeparationOfDutyViolation("提出者不可核准自己的升權")
    if not isinstance(content_hash, str) or content_hash != row["content_hash"]:
        raise ContentHashMismatch("核准內容已改變")
    if not isinstance(reason, str) or len(reason.strip()) < 4:
        raise ValidationError("核准 reason 至少 4 個字元")
    return repo.approve_revision(revision_id, principal_id, content_hash, reason.strip())


def activate_revision(repo, *, principal_id: str, revision_id: str,
                      if_match: object) -> dict:
    row = repo.get_revision(revision_id)
    if row is None:
        raise RevisionNotFound(revision_id)
    require_capability(repo, principal_id=principal_id,
                       capability_code="authorization.role.activate", site_id=_site_id(row))
    if row["status"] not in {"APPROVED", "IMPACT_PREVIEW"}:
        raise InvalidTransition("角色尚未完成預覽或必要核准")
    return repo.activate_revision(revision_id, principal_id, parse_if_match(if_match))


def assign_role(repo, *, principal_id: str, current_tenant_id: str,
                body: object, idempotency_key: object) -> dict:
    key = validate_idempotency_key(idempotency_key)
    values = validate_assignment(body, current_tenant_id)
    require_capability(repo, principal_id=principal_id,
                       capability_code="authorization.role.assign", site_id=values["site_id"])
    role_caps = repo.active_capabilities(values["role_code"])
    if not role_caps and values["role_code"] != "restricted_external":
        raise InvalidTransition("角色尚未啟用或沒有可指派能力")
    actor_caps = repo.capabilities_for_principal(principal_id, values["site_id"])
    missing = sorted(role_caps - actor_caps)
    if missing:
        raise PermissionDenied("不得指派超過自己權限的角色: " + ", ".join(missing))
    request_hash = hashlib.sha256(json.dumps(values, ensure_ascii=False, sort_keys=True,
                                             separators=(",", ":")).encode()).hexdigest()
    return repo.assign_role(values, key, request_hash, principal_id)


def revoke_assignment(repo, *, principal_id: str, assignment_id: str,
                      reason: object) -> dict:
    assignment = repo.get_assignment(assignment_id)
    if assignment is None:
        raise RevisionNotFound(assignment_id)
    require_capability(repo, principal_id=principal_id,
                       capability_code="authorization.role.assign", site_id=assignment.get("site_id"))
    if not isinstance(reason, str) or len(reason.strip()) < 8:
        raise ValidationError("reason 至少 8 個字元")
    return repo.revoke_assignment(assignment_id, principal_id, reason.strip())
