"""Pure validation and errors for runtime capability authorization."""
from __future__ import annotations

import re
import uuid

_CAPABILITY_RE = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*){2,4}$")


class ValidationError(Exception):
    """Authorization input is malformed and must fail closed."""


class PermissionDenied(Exception):
    """Principal does not have the required capability in this scope."""


def validate_capability_code(value: object) -> str:
    if not isinstance(value, str) or not _CAPABILITY_RE.fullmatch(value):
        raise ValidationError("capability_code 格式不合法")
    return value


def validate_uuid(value: object, field: str) -> str:
    if not isinstance(value, str):
        raise ValidationError("%s 必須是 UUID" % field)
    try:
        return str(uuid.UUID(value))
    except ValueError as exc:
        raise ValidationError("%s 必須是 UUID" % field) from exc

