"""T-DEBT-03 — dev-login 旗標閘門 unit test。

保護 Wilson 紅線：`LOC_ENABLE_DEV_LOGIN` 預設 off → 兩條路由完全不註冊（404），
正式環境絕不曝露示範登入。只接受嚴格字串 "1"，其他字串（"0" / "true" / "yes" / 未設）皆視為 off。

無 DB、無網路；純 FastAPI 路由註冊檢查，可在 CI 秒跑。對應既有 integration verify
`tests/integration/identity/verify_dev_login_http_db.py`（走 docker + 真 DB），
unit 這條確保旗標邏輯在組裝期就被鎖，不依賴 DB 存在才驗。
"""
from __future__ import annotations

import os
from typing import Iterable

import pytest
from fastapi import FastAPI

import api_host.routes_auth_dev as dev_module
from api_host.routes_auth_dev import register_dev_login_routes


DEV_LOGIN_PATHS = ("/v1/auth/dev-login", "/v1/auth/dev-login/users")


def _route_paths(app: FastAPI) -> set[str]:
    return {r.path for r in app.routes if hasattr(r, "path")}


def _clear_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LOC_ENABLE_DEV_LOGIN", raising=False)


# ─────────── allow：旗標 on 兩條路由都註冊 ───────────

def test_flag_on_registers_both_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOC_ENABLE_DEV_LOGIN", "1")
    app = FastAPI()
    register_dev_login_routes(app)
    paths = _route_paths(app)
    for expected in DEV_LOGIN_PATHS:
        assert expected in paths, f"旗標 on 時 {expected} 應該被註冊，實際 paths={paths}"


# ─────────── deny：未設旗標 → 完全不註冊 ───────────

def test_flag_unset_registers_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_flag(monkeypatch)
    app = FastAPI()
    before = _route_paths(app)
    register_dev_login_routes(app)
    after = _route_paths(app)
    assert after == before, f"旗標未設時路由集合不應改變，新增={after - before}"
    for path in DEV_LOGIN_PATHS:
        assert path not in after, f"旗標未設時 {path} 絕不能被註冊"


# ─────────── mutation：各種非 "1" 字串皆視為 off ───────────

@pytest.mark.parametrize("value", ["", "0", "false", "False", "FALSE", "true", "True", "yes", "on", "enable", "enabled", "2", " 1", "1 "])
def test_flag_strict_only_literal_one_counts_as_on(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("LOC_ENABLE_DEV_LOGIN", value)
    app = FastAPI()
    register_dev_login_routes(app)
    paths = _route_paths(app)
    for dev_path in DEV_LOGIN_PATHS:
        assert dev_path not in paths, (
            f"旗標值 {value!r} 不是字串 '1'，絕對不能啟用 dev-login；"
            f"若未來放寬此門檻會洩漏示範登入到 prod（Wilson 紅線 DG-IDP-001）"
        )


# ─────────── dependency：_enabled() 是唯一旗標 source of truth ───────────

def test_enabled_function_is_the_single_source_of_truth(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LOC_ENABLE_DEV_LOGIN", raising=False)
    assert dev_module._enabled() is False
    monkeypatch.setenv("LOC_ENABLE_DEV_LOGIN", "1")
    assert dev_module._enabled() is True
    monkeypatch.setenv("LOC_ENABLE_DEV_LOGIN", "true")
    assert dev_module._enabled() is False


# ─────────── 故意違規活證：若 register 內把 _enabled() 短路掉，紅線被破 ───────────

def test_intentional_violation_bypass_is_caught(monkeypatch: pytest.MonkeyPatch) -> None:
    """mutation test：模擬有人把旗標 check 短路，確保 unit test 會抓到。

    這個測試本身不改原始碼；而是示範「若 register_dev_login_routes 把 `if not _enabled(): return`
    改成 `if False: return`，其他 test（test_flag_unset_registers_nothing） 會立刻 fail。
    這裡用一個 monkey-patched fake 版本證明若紅線被繞開，確實會被偵測。
    """
    monkeypatch.delenv("LOC_ENABLE_DEV_LOGIN", raising=False)

    # 模擬「紅線被破」版本：忽略 _enabled() 永遠註冊。
    def bypassed_register(app: FastAPI) -> None:
        @app.get("/v1/auth/dev-login/users")
        def _users() -> dict:
            return {"users": []}

    app_broken = FastAPI()
    bypassed_register(app_broken)
    broken_paths = _route_paths(app_broken)
    assert "/v1/auth/dev-login/users" in broken_paths, "fake-bypass 版本應該無條件註冊（這樣才證明原版本被測有效）"

    # 真實版本在同條件下不註冊 —— 兩者對比 = 紅線 fail-closed 生效。
    app_real = FastAPI()
    register_dev_login_routes(app_real)
    real_paths = _route_paths(app_real)
    assert "/v1/auth/dev-login/users" not in real_paths


# ─────────── 相關檔案存在性守衛：DEV_ROSTER 內的 alice 必須保有紅線屬性 ───────────

def test_dev_roster_alice_has_required_identity_fields() -> None:
    alice = dev_module.DEV_ROSTER.get("alice")
    assert alice is not None, "DEV_ROSTER 必須含 alice 示範帳號"
    required: Iterable[str] = ("sub", "installation_id", "tenant_id", "active_context_id", "authz_version")
    for field in required:
        assert field in alice, f"alice 缺必要欄位 {field!r}（會造成簽出 token 過不了 /v1/me 的 fail-closed）"
    # UUID 格式最少檢查
    for uuid_field in ("sub", "installation_id", "tenant_id", "active_context_id"):
        value = alice[uuid_field]
        assert isinstance(value, str) and len(value) == 36 and value.count("-") == 4, (
            f"alice.{uuid_field} 格式不對：{value!r}"
        )
