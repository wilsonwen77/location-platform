"""api-host 認證接取：設定、port adapters、FastAPI 依賴、以及 AuthError→Problem 映射。

對外錯誤只用 T02 已凍結碼（generated/errors.py）：缺 token=AUTH_TOKEN_MISSING(401)、
其餘驗證失敗=AUTH_TOKEN_INVALID(401)。不洩漏 granular 原因給客戶端。
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass

from fastapi import Request

from api_host.generated.errors import ERROR_HTTP_STATUS, ErrorCode
from modules.identity import jws
from modules.identity.application import VerifiedPrincipal, verify_access_token
from modules.identity.domain import AUTH_TOKEN_INVALID, AUTH_TOKEN_MISSING, AuthError, DenyReason


@dataclass(frozen=True)
class AuthConfig:
    iss: str
    aud: str
    secret: bytes
    kid: str


class SystemClock:
    def now_epoch(self) -> int:
        return int(time.time())


class SingleKeySecrets:
    """單把 HS256 測試密鑰；真 IdP 置換時改成依 kid 查 JWKS。

    F7（R4 定案）：驗 header 的 kid。expected_kid 強制必填；header kid 不符（含未知／缺／None／空字串）
    → 直接拋 jws.JwsError → 驗證器收斂成 401（fail-closed）。不回空密鑰 b""，因 b"" 是合法 HMAC 金鑰、
    會被空金鑰自簽 token 吻合而繞過（Codex R3 P1 教訓）。
    """

    def __init__(self, secret: bytes, expected_kid: str) -> None:
        # F7 修補：expected_kid 強制必填非空；移除可選預設，杜絕「忘了傳 kid 就整個不驗 kid」的 fail-open。
        if not expected_kid:
            raise ValueError("SingleKeySecrets 需要非空 expected_kid")
        self._secret = secret
        self._kid = expected_kid

    def secret_for(self, header: dict) -> bytes:
        # F7(R4 安全修補)：未知/缺 kid 必須「直接拒絕」，不可回空密鑰 b""——
        # b"" 是合法 HMAC 金鑰，攻擊者可用空金鑰自簽任意 claims 繞過（Codex R3 P1）。
        # 拋 JwsError，由 application 層收斂成 401（不洩漏細節）。
        if header.get("kid") != self._kid:
            raise jws.JwsError("未知或缺少 kid")
        return self._secret


class NoRevocation:
    def is_revoked(self, sid: str, jti: str) -> bool:
        return False


class StaticAuthz:
    def __init__(self, version: int) -> None:
        self._version = version

    def current_authz_version(self, **kwargs) -> int:
        return self._version


def to_problem(code: str, trace_id: str, detail: str = "") -> tuple[int, dict]:
    ec = ErrorCode(code)
    status = ERROR_HTTP_STATUS[ec]
    body = {
        "type": "about:blank", "title": code, "status": status,
        "code": code, "trace_id": trace_id,
    }
    if detail:
        body["detail"] = detail
    return status, body


def new_trace_id() -> str:
    return uuid.uuid4().hex  # 32 字元，符合 Problem.trace_id 長度 16-64


def make_require_principal(app):
    """回傳 FastAPI 依賴：由 Authorization: Bearer 取 token → 驗證 → VerifiedPrincipal。
    失敗拋 AuthError，由 app 的例外處理器轉 Problem。"""

    def require_principal(request: Request) -> VerifiedPrincipal:
        # F1/F2 修補：未完整設定（缺 auth/secrets/revocation/authz）的入口殼一律 fail-closed，
        # 絕不放行、也不讓 verify_access_token 因 None 依賴崩成 500。對外以 401 INVALID 呈現。
        cfg: AuthConfig = app.state.auth
        if (cfg is None or app.state.secrets is None
                or app.state.revocation is None or app.state.authz is None
                or app.state.engine is None):
            raise AuthError(AUTH_TOKEN_INVALID, DenyReason.MALFORMED, "auth 未完整設定（fail-closed）")
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            raise AuthError(AUTH_TOKEN_MISSING, DenyReason.MALFORMED, "缺 Bearer token")
        token = header[len("Bearer "):].strip()
        return verify_access_token(
            token, expected_iss=cfg.iss, expected_aud=cfg.aud,
            secrets=app.state.secrets, clock=app.state.clock,
            revocation=app.state.revocation, authz=app.state.authz,
        )

    return require_principal
