"""identity 領域模型：JWT claims、驗證失敗語意、純 claim 驗證規則。

純標準庫（dataclasses/typing），不依賴 pydantic/fastapi，才能被 `python scripts/verify-auth.py`
在本機 3.12.10 直接 import 與實跑（見 jws.py 的版本卡點說明）。

對外錯誤碼只用 T02 已凍結的 AUTH_TOKEN_INVALID / AUTH_TOKEN_MISSING（errors.py:10-11，皆 401），
不新造契約碼。granular 的 DenyReason 僅供測試/稽核辨識是哪一道關卡擋下，不外洩給客戶端
（避免洩漏「token 為何無效」的細節；對外一律 401 AUTH_TOKEN_INVALID）。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

# 對外錯誤碼（對應 generated/errors.py 已凍結值）。
AUTH_TOKEN_MISSING = "AUTH_TOKEN_MISSING"
AUTH_TOKEN_INVALID = "AUTH_TOKEN_INVALID"


class DenyReason:
    """granular 內部原因（不外洩）。"""

    BAD_ALG = "BAD_ALG"
    BAD_SIGNATURE = "BAD_SIGNATURE"
    MALFORMED = "MALFORMED"
    MISSING_CLAIM = "MISSING_CLAIM"
    BAD_TYPE = "BAD_TYPE"
    BAD_ISS = "BAD_ISS"
    BAD_AUD = "BAD_AUD"
    EXPIRED = "EXPIRED"
    NOT_YET_VALID = "NOT_YET_VALID"
    BAD_IAT = "BAD_IAT"
    REVOKED = "REVOKED"
    STALE_AUTHZ_VERSION = "STALE_AUTHZ_VERSION"


# access token 壽命上限（秒）：POC 10 分、上限放寬到 1 小時作防呆；超長命 token 一律拒。
MAX_TOKEN_LIFETIME_SECONDS = 3600


class AuthError(Exception):
    """驗證失敗。code=對外 401 碼；reason=granular 內部原因（稽核用）。"""

    def __init__(self, code: str, reason: str, detail: str = "") -> None:
        super().__init__("%s/%s%s" % (code, reason, (": " + detail) if detail else ""))
        self.code = code
        self.reason = reason
        self.detail = detail


# PLATFORM-T04 固定 17 claims（11 任務卡:40 / 意圖:25）。
REQUIRED_CLAIMS: tuple[str, ...] = (
    "iss", "aud", "sub", "jti", "sid", "iat", "nbf", "exp",
    "installation_id", "brand_id", "tenant_id", "active_context_id",
    "organization_id", "membership_id", "authz_version", "acr", "amr",
)

_STRING_CLAIMS = (
    "iss", "sub", "jti", "sid", "installation_id", "brand_id", "tenant_id",
    "active_context_id", "organization_id", "membership_id", "acr",
)
_INT_CLAIMS = ("iat", "nbf", "exp", "authz_version")


@dataclass(frozen=True)
class TokenClaims:
    iss: str
    aud: Any  # 字串或字串陣列（RFC 7519）
    sub: str
    jti: str
    sid: str
    iat: int
    nbf: int
    exp: int
    installation_id: str
    brand_id: str
    tenant_id: str
    active_context_id: str
    organization_id: str
    membership_id: str
    authz_version: int
    acr: str
    amr: Any  # 字串陣列

    @staticmethod
    def parse(payload: dict) -> "TokenClaims":
        for name in REQUIRED_CLAIMS:
            if name not in payload:
                raise AuthError(AUTH_TOKEN_INVALID, DenyReason.MISSING_CLAIM, "缺 claim: %s" % name)
        for name in _STRING_CLAIMS:
            if not isinstance(payload[name], str) or payload[name] == "":
                raise AuthError(AUTH_TOKEN_INVALID, DenyReason.BAD_TYPE, "%s 必須是非空字串" % name)
        for name in _INT_CLAIMS:
            # bool 是 int 子類，明確排除，避免 true 被當 1。
            if isinstance(payload[name], bool) or not isinstance(payload[name], int):
                raise AuthError(AUTH_TOKEN_INVALID, DenyReason.BAD_TYPE, "%s 必須是整數 NumericDate" % name)
        aud = payload["aud"]
        if not (isinstance(aud, str) and aud) and not _is_nonempty_str_list(aud):
            raise AuthError(AUTH_TOKEN_INVALID, DenyReason.BAD_TYPE, "aud 必須是非空字串或字串陣列")
        amr = payload["amr"]
        if not _is_str_list(amr):
            raise AuthError(AUTH_TOKEN_INVALID, DenyReason.BAD_TYPE, "amr 必須是字串陣列")
        return TokenClaims(
            iss=payload["iss"], aud=aud, sub=payload["sub"], jti=payload["jti"], sid=payload["sid"],
            iat=payload["iat"], nbf=payload["nbf"], exp=payload["exp"],
            installation_id=payload["installation_id"], brand_id=payload["brand_id"],
            tenant_id=payload["tenant_id"], active_context_id=payload["active_context_id"],
            organization_id=payload["organization_id"], membership_id=payload["membership_id"],
            authz_version=payload["authz_version"], acr=payload["acr"], amr=amr,
        )


def _is_str_list(v: Any) -> bool:
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


def _is_nonempty_str_list(v: Any) -> bool:
    return _is_str_list(v) and len(v) > 0 and all(x != "" for x in v)


# ── 純規則：每道都獨立可呼叫，才能逐條做 mutation ──────────────────

def check_issuer(claims: TokenClaims, expected_iss: str) -> None:
    if claims.iss != expected_iss:
        raise AuthError(AUTH_TOKEN_INVALID, DenyReason.BAD_ISS, "iss 不符")


def check_audience(claims: TokenClaims, expected_aud: str) -> None:
    ok = (claims.aud == expected_aud) if isinstance(claims.aud, str) else (expected_aud in claims.aud)
    if not ok:
        raise AuthError(AUTH_TOKEN_INVALID, DenyReason.BAD_AUD, "aud 不符")


def check_not_expired(claims: TokenClaims, now: int, leeway: int = 0) -> None:
    if not (claims.exp > now - leeway):
        raise AuthError(AUTH_TOKEN_INVALID, DenyReason.EXPIRED, "token 已過期")


def check_not_before(claims: TokenClaims, now: int, leeway: int = 0) -> None:
    if claims.nbf > now + leeway:
        raise AuthError(AUTH_TOKEN_INVALID, DenyReason.NOT_YET_VALID, "nbf 在未來")


def check_issued_at(
    claims: TokenClaims, now: int, leeway: int = 0,
    max_lifetime: int = MAX_TOKEN_LIFETIME_SECONDS,
) -> None:
    """iat 時間窗一致性（F8 修補）：
    - iat 不得在未來（簽發時間造假）。
    - 時間窗順序 iat <= nbf <= exp，防止 iat/nbf 晚於 exp 的畸形 token。
    - exp - iat 不得超過壽命上限，擋超長命 token。
    """
    if claims.iat > now + leeway:
        raise AuthError(AUTH_TOKEN_INVALID, DenyReason.BAD_IAT, "iat 在未來")
    if claims.iat > claims.exp or claims.nbf > claims.exp:
        raise AuthError(AUTH_TOKEN_INVALID, DenyReason.BAD_IAT, "時間窗不一致（iat/nbf 晚於 exp）")
    if claims.exp - claims.iat > max_lifetime:
        raise AuthError(AUTH_TOKEN_INVALID, DenyReason.BAD_IAT,
                        "token 壽命超過上限 %ds" % max_lifetime)


def check_authz_version(claims: TokenClaims, current: int) -> None:
    # 撤銷機制：authoritative 值一 bump，所有舊 token 立即失效。
    if claims.authz_version != current:
        raise AuthError(AUTH_TOKEN_INVALID, DenyReason.STALE_AUTHZ_VERSION,
                        "authz_version 舊（token=%s current=%s）" % (claims.authz_version, current))


# RLS 情境注入會用到的、必須是 UUID 的 claims。
_CONTEXT_UUID_CLAIMS = ("sub", "installation_id", "tenant_id", "active_context_id")


def check_context_uuids(claims: TokenClaims) -> None:
    """B 修補（fail-closed）：sub／installation_id／tenant_id／active_context_id 之後會被當 UUID
    注入 `SET LOCAL app.*` 與 DB 查詢。若非合法 UUID，必須在驗證層就以 401 拒絕，
    不可留到 context 層 `uuid.UUID()` 丟 ValueError 造成 HTTP 500。

    POC 契約：本地 test issuer 的 `sub` 直接攜帶 principals.id（UUID）。真實 OIDC 的字串 subject
    需由 OIDC adapter 先經 tenant＋subject 映射成 principal UUID 後再簽發，介面（ports.SecretResolver）不變。
    """
    for name in _CONTEXT_UUID_CLAIMS:
        val = getattr(claims, name)
        try:
            uuid.UUID(val)
        except (ValueError, AttributeError, TypeError):
            raise AuthError(AUTH_TOKEN_INVALID, DenyReason.BAD_TYPE,
                            "%s 必須是 UUID（POC：sub 攜帶 principal id）" % name)
