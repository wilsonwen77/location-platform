#!/usr/bin/env python3
"""Runtime capability guard unit checks（pytest + script 兩用）。

T-DEBT-04（2026-11-04）：
原本是純 script（頂層 `raise SystemExit`）造成 `pytest tests/unit/` 全套 INTERNALERROR。
改寫為 pytest test function + 保留 `if __name__ == "__main__":` script 區塊，
兩種 CI 使用姿勢並存：`python this.py` 仍有 AUTHORIZATION_RESULT 行輸出與 exit code。
不改任何被測邏輯；只改測試格式。
"""
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

try:
    from modules.authorization.application import require_capability
    from modules.authorization.domain import (
        PermissionDenied,
        ValidationError,
        validate_capability_code,
    )
    _IMPORT_OK = True
except (ImportError, ModuleNotFoundError):
    _IMPORT_OK = False


_PRINCIPAL = "a0000000-0000-0000-0000-0000000000a1"
_SITE = "50000000-0000-0000-0000-0000000000a1"
_CODE = "facilities.building.manage"


class _FakeRepo:
    def __init__(self, allowed: bool) -> None:
        self.allowed = allowed
        self.calls: list[tuple[str, str, str]] = []

    def has_capability(self, principal_id: str, capability_code: str, site_id: str) -> bool:
        self.calls.append((principal_id, capability_code, site_id))
        return self.allowed


# ─────────── pytest tests ───────────

def test_authorization_module_can_be_imported() -> None:
    assert _IMPORT_OK, "modules.authorization 應可 import，否則本專案授權層無法啟動"


@pytest.mark.skipif(not _IMPORT_OK, reason="authorization module not importable")
def test_valid_capability_code_round_trips() -> None:
    assert validate_capability_code(_CODE) == _CODE


@pytest.mark.skipif(not _IMPORT_OK, reason="authorization module not importable")
def test_invalid_capability_code_is_rejected() -> None:
    with pytest.raises(ValidationError):
        validate_capability_code("facilities;drop")


@pytest.mark.skipif(not _IMPORT_OK, reason="authorization module not importable")
def test_allow_path_delegates_exact_context_to_repository() -> None:
    repo = _FakeRepo(True)
    require_capability(repo, principal_id=_PRINCIPAL, capability_code=_CODE, site_id=_SITE)
    assert repo.calls == [(_PRINCIPAL, _CODE, _SITE)]


@pytest.mark.skipif(not _IMPORT_OK, reason="authorization module not importable")
def test_missing_capability_raises_permission_denied() -> None:
    with pytest.raises(PermissionDenied):
        require_capability(
            _FakeRepo(False),
            principal_id=_PRINCIPAL,
            capability_code=_CODE,
            site_id=_SITE,
        )


# ─────────── script 兩用區（保留原 CI / 手動執行姿勢）───────────

if __name__ == "__main__":
    passed = 0
    failed = 0

    def _check(name: str, condition: bool) -> None:
        global passed, failed
        if condition:
            passed += 1
            print("PASS:", name)
        else:
            failed += 1
            print("FAIL:", name)

    _check("authorization module exists", _IMPORT_OK)
    if _IMPORT_OK:
        _check("valid capability", validate_capability_code(_CODE) == _CODE)
        try:
            validate_capability_code("facilities;drop")
            _check("invalid capability denied", False)
        except ValidationError:
            _check("invalid capability denied", True)

        allow_repo = _FakeRepo(True)
        require_capability(
            allow_repo, principal_id=_PRINCIPAL, capability_code=_CODE, site_id=_SITE
        )
        _check(
            "allow delegates exact context",
            allow_repo.calls == [(_PRINCIPAL, _CODE, _SITE)],
        )

        try:
            require_capability(
                _FakeRepo(False),
                principal_id=_PRINCIPAL,
                capability_code=_CODE,
                site_id=_SITE,
            )
            _check("missing capability denied", False)
        except PermissionDenied:
            _check("missing capability denied", True)

    print("AUTHORIZATION_RESULT=%d/%d PASS failed=%d" % (passed, passed + failed, failed))
    raise SystemExit(1 if failed else 0)
