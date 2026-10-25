"""角色修訂的純驗證、狀態與錯誤。"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime

from .domain import validate_capability_code
from .role_templates import ROLE_TEMPLATES

_ROLE_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{2,63}$")
_IDEMPOTENCY_RE = re.compile(r"^[A-Za-z0-9._:-]{16,128}$")
SCOPE_TYPES = {"tenant", "site", "group", "self"}


class RoleError(Exception):
    pass


class ValidationError(RoleError):
    pass


class ScopeDenied(RoleError):
    pass


class PermissionDenied(RoleError):
    pass


class RevisionNotFound(RoleError):
    pass


class InvalidTransition(RoleError):
    pass


class SeparationOfDutyViolation(RoleError):
    pass


class ContentHashMismatch(RoleError):
    pass


class VersionConflict(RoleError):
    pass


class IdempotencyConflict(RoleError):
    pass


def _uuid(value: object, field: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValidationError(f"{field} 必須是 UUID") from exc


def validate_idempotency_key(value: object) -> str:
    if not isinstance(value, str) or not _IDEMPOTENCY_RE.fullmatch(value):
        raise ValidationError("Idempotency-Key 須為 16..128 個安全字元")
    return value


def validate_role_create(body: object, current_tenant_id: str) -> dict:
    if not isinstance(body, dict):
        raise ValidationError("request body 必須是 object")
    tenant_id = _uuid(body.get("tenant_id"), "tenant_id")
    if tenant_id != _uuid(current_tenant_id, "current_tenant_id"):
        raise ScopeDenied("不得建立其他租戶的角色")
    role_code = body.get("role_code")
    if not isinstance(role_code, str) or not _ROLE_CODE_RE.fullmatch(role_code):
        raise ValidationError("role_code 格式不合法")
    reason = body.get("reason")
    if not isinstance(reason, str) or len(reason.strip()) < 8:
        raise ValidationError("reason 至少 8 個字元")
    template_code = body.get("template_code")
    if template_code is not None and template_code not in ROLE_TEMPLATES:
        raise ValidationError("template_code 不在六套範本中")
    capabilities = body.get("capabilities")
    if not isinstance(capabilities, list) or any(not isinstance(v, str) for v in capabilities):
        raise ValidationError("capabilities 必須是字串陣列")
    try:
        capabilities = sorted({validate_capability_code(v) for v in capabilities})
    except Exception as exc:
        raise ValidationError(str(exc)) from exc
    scope = body.get("scope")
    if not isinstance(scope, dict) or scope.get("type") not in SCOPE_TYPES:
        raise ValidationError("scope.type 只允許 tenant/site/group/self")
    scope = {"type": scope["type"]}
    if scope["type"] in {"site", "group"}:
        scope["id"] = _uuid(body["scope"].get("id"), "scope.id")
    elif body["scope"].get("id") is not None:
        scope["id"] = _uuid(body["scope"].get("id"), "scope.id")
    values = {
        "tenant_id": tenant_id, "role_code": role_code, "template_code": template_code,
        "template_version": ROLE_TEMPLATES[template_code]["version"] if template_code else None,
        "reason": reason.strip(), "capabilities": capabilities, "scope": scope,
    }
    values["content_hash"] = content_hash(values)
    return values


def content_hash(values: dict) -> str:
    canonical = json.dumps(values, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def parse_if_match(value: object) -> int:
    if not isinstance(value, str):
        raise VersionConflict("缺 If-Match")
    raw = value.strip()
    if raw.startswith('W/"') and raw.endswith('"'):
        raw = raw[3:-1]
    elif raw.startswith('"') and raw.endswith('"'):
        raw = raw[1:-1]
    try:
        version = int(raw)
    except ValueError as exc:
        raise VersionConflict("If-Match 格式不合法") from exc
    if version < 1:
        raise VersionConflict("If-Match 必須大於 0")
    return version


def validate_assignment(body: object, current_tenant_id: str) -> dict:
    if not isinstance(body, dict):
        raise ValidationError("request body 必須是 object")
    tenant_id = _uuid(body.get("tenant_id"), "tenant_id")
    if tenant_id != _uuid(current_tenant_id, "current_tenant_id"):
        raise ScopeDenied("不得指派其他租戶的角色")
    principal_id = _uuid(body.get("principal_id"), "principal_id")
    role_code = body.get("role_code")
    if not isinstance(role_code, str) or not _ROLE_CODE_RE.fullmatch(role_code):
        raise ValidationError("role_code 格式不合法")
    site_id = body.get("site_id")
    site_id = _uuid(site_id, "site_id") if site_id is not None else None
    valid_until = body.get("valid_until")
    if valid_until is not None:
        if not isinstance(valid_until, str):
            raise ValidationError("valid_until 必須是 ISO-8601")
        try:
            datetime.fromisoformat(valid_until.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValidationError("valid_until 必須是 ISO-8601") from exc
    reason = body.get("reason")
    if not isinstance(reason, str) or len(reason.strip()) < 8:
        raise ValidationError("reason 至少 8 個字元")
    return {"tenant_id": tenant_id, "principal_id": principal_id,
            "role_code": role_code, "site_id": site_id,
            "valid_until": valid_until, "reason": reason.strip()}
