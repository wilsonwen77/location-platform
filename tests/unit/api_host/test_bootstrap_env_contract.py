"""PLATFORM-T15-DEPLOY-SLICE2A：bootstrap env 契約 fail-closed 測試。

這些測試只碰 bootstrap.py 的 helper（_env_or_fail／_secret_bytes／_int_env_or_fail）
與 BootstrapError 類別，不呼叫 build_app()，因此不需要 FastAPI/SQLAlchemy 已安裝、
可在純 Python 3.10+ 跑。

執行：
  cd D:/location/platform
  python -m pytest tests/unit/api_host/test_bootstrap_env_contract.py -v
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest


_PLATFORM_ROOT = Path(__file__).resolve().parents[3]
_API_HOST_SRC = _PLATFORM_ROOT / "apps" / "api-host" / "src"
if str(_API_HOST_SRC) not in sys.path:
    sys.path.insert(0, str(_API_HOST_SRC))

from api_host.bootstrap import (  # noqa: E402 — must come after sys.path tweak
    BootstrapError,
    _env_or_fail,
    _int_env_or_fail,
    _secret_bytes,
)


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch):
    """每個測試開跑前清掉所有 TEST_LOC_* 鍵，確保互不污染。"""
    for key in list(os.environ):
        if key.startswith("TEST_LOC_"):
            monkeypatch.delenv(key, raising=False)
    yield


# ─────────── allow：正常輸入 ───────────

def test_env_or_fail_returns_value(monkeypatch):
    monkeypatch.setenv("TEST_LOC_FOO", "bar")
    assert _env_or_fail("TEST_LOC_FOO") == "bar"


def test_secret_bytes_accepts_32_chars(monkeypatch):
    monkeypatch.setenv("TEST_LOC_SECRET", "a" * 32)
    assert _secret_bytes("TEST_LOC_SECRET") == b"a" * 32


def test_int_env_or_fail_parses_integer(monkeypatch):
    monkeypatch.setenv("TEST_LOC_VERSION", "7")
    assert _int_env_or_fail("TEST_LOC_VERSION") == 7


# ─────────── deny-missing：缺 env ───────────

def test_env_or_fail_missing_raises():
    with pytest.raises(BootstrapError, match="TEST_LOC_MISSING"):
        _env_or_fail("TEST_LOC_MISSING")


def test_secret_bytes_missing_raises():
    with pytest.raises(BootstrapError, match="TEST_LOC_MISSING_SECRET"):
        _secret_bytes("TEST_LOC_MISSING_SECRET")


def test_int_env_or_fail_missing_raises():
    with pytest.raises(BootstrapError, match="TEST_LOC_MISSING_INT"):
        _int_env_or_fail("TEST_LOC_MISSING_INT")


# ─────────── deny-empty：空字串／純空白 ───────────

def test_env_or_fail_empty_string_raises(monkeypatch):
    monkeypatch.setenv("TEST_LOC_EMPTY", "")
    with pytest.raises(BootstrapError, match="TEST_LOC_EMPTY"):
        _env_or_fail("TEST_LOC_EMPTY")


def test_env_or_fail_whitespace_only_raises(monkeypatch):
    monkeypatch.setenv("TEST_LOC_SPACES", "   \t  ")
    with pytest.raises(BootstrapError, match="TEST_LOC_SPACES"):
        _env_or_fail("TEST_LOC_SPACES")


# ─────────── deny-short-secret：弱密鑰 ───────────

def test_secret_bytes_too_short_raises(monkeypatch):
    monkeypatch.setenv("TEST_LOC_WEAK", "short")
    with pytest.raises(BootstrapError, match=r">= 32"):
        _secret_bytes("TEST_LOC_WEAK")


def test_secret_bytes_31_chars_still_rejected(monkeypatch):
    """邊界測：31 字必須被擋，避免 off-by-one。"""
    monkeypatch.setenv("TEST_LOC_BOUNDARY", "a" * 31)
    with pytest.raises(BootstrapError, match=r">= 32"):
        _secret_bytes("TEST_LOC_BOUNDARY")


# ─────────── deny-non-int：格式錯 ───────────

def test_int_env_or_fail_non_integer_raises(monkeypatch):
    monkeypatch.setenv("TEST_LOC_BAD", "abc")
    with pytest.raises(BootstrapError, match="TEST_LOC_BAD"):
        _int_env_or_fail("TEST_LOC_BAD")


def test_int_env_or_fail_float_raises(monkeypatch):
    """float 字串（例如 "7.5"）必須被擋，int() 無法處理含小數點字串。"""
    monkeypatch.setenv("TEST_LOC_FLOAT", "7.5")
    with pytest.raises(BootstrapError, match="TEST_LOC_FLOAT"):
        _int_env_or_fail("TEST_LOC_FLOAT")


# ─────────── BootstrapError 型別檢查 ───────────

def test_bootstrap_error_is_runtime_error():
    """BootstrapError 必須繼承 RuntimeError，確保 except RuntimeError 可以攔到。"""
    assert issubclass(BootstrapError, RuntimeError)
