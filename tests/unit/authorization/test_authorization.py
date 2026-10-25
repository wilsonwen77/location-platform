#!/usr/bin/env python3
"""Runtime capability guard unit checks."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

passed = 0
failed = 0


def check(name, condition):
    global passed, failed
    if condition:
        passed += 1
        print("PASS:", name)
    else:
        failed += 1
        print("FAIL:", name)


try:
    from modules.authorization.application import require_capability
    from modules.authorization.domain import PermissionDenied, ValidationError, validate_capability_code
    imported = True
except (ImportError, ModuleNotFoundError):
    imported = False

check("authorization module exists", imported)

if imported:
    class Repo:
        def __init__(self, allowed):
            self.allowed = allowed
            self.calls = []

        def has_capability(self, principal_id, capability_code, site_id):
            self.calls.append((principal_id, capability_code, site_id))
            return self.allowed

    principal = "a0000000-0000-0000-0000-0000000000a1"
    site = "50000000-0000-0000-0000-0000000000a1"
    code = "facilities.building.manage"
    check("valid capability", validate_capability_code(code) == code)
    try:
        validate_capability_code("facilities;drop")
        check("invalid capability denied", False)
    except ValidationError:
        check("invalid capability denied", True)

    allow = Repo(True)
    require_capability(allow, principal_id=principal, capability_code=code, site_id=site)
    check("allow delegates exact context", allow.calls == [(principal, code, site)])

    try:
        require_capability(Repo(False), principal_id=principal,
                           capability_code=code, site_id=site)
        check("missing capability denied", False)
    except PermissionDenied:
        check("missing capability denied", True)

print("AUTHORIZATION_RESULT=%d/%d PASS failed=%d" % (passed, passed + failed, failed))
raise SystemExit(1 if failed else 0)

