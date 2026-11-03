"""api-host 正式啟動 bootstrap：讀 env → 組 adapter → create_app。

用法（配合 uvicorn factory 模式）：
  uvicorn api_host.bootstrap:build_app --factory --host 0.0.0.0 --port 8000

PLATFORM-T15-DEPLOY-SLICE2A：不改 main.create_app 契約、不改 identity 驗證邏輯、
不產生真實密鑰。缺 env／短金鑰／格式錯一律 BootstrapError fail-closed。

正式 IdP 另案（DG-IDP-001）；本 bootstrap 只用 LocalTestIssuer HS256 契約。
"""
from __future__ import annotations

import os


_MIN_SECRET_LEN = 32  # SingleKeySecrets F7 延伸：禁空金鑰外也禁短金鑰，避免弱密鑰入正式。


class BootstrapError(RuntimeError):
    """env 缺值／格式不對；fail-closed、不自動補預設。"""


def _env_or_fail(key: str) -> str:
    value = os.environ.get(key)
    if value is None or value.strip() == "":
        raise BootstrapError("env %s 未設定或為空字串" % key)
    return value


def _secret_bytes(key: str) -> bytes:
    value = _env_or_fail(key)
    if len(value) < _MIN_SECRET_LEN:
        raise BootstrapError(
            "env %s 長度必須 >= %d；短金鑰禁入正式" % (key, _MIN_SECRET_LEN)
        )
    return value.encode("utf-8")


def _int_env_or_fail(key: str) -> int:
    value = _env_or_fail(key)
    try:
        return int(value)
    except ValueError as exc:
        raise BootstrapError("env %s 必須為整數：%r" % (key, value)) from exc


def build_app():
    """FastAPI 工廠；配合 `uvicorn --factory` 使用。

    7 個必要 env 任一缺或格式錯一律 BootstrapError；容器會在啟動時直接 crash、
    不會以 degraded 狀態對外服務（避免「空金鑰自簽 token 可通過」類繞過）。

    延後 import `api_host.security` 與 `api_host.main`，讓本模組可在未安裝
    FastAPI/SQLAlchemy 的環境被 import（例如 unit 測 helper function）。
    """
    from api_host import security
    from api_host.main import create_app

    dsn = _env_or_fail("LOC_API_DSN")
    iss = _env_or_fail("LOC_AUTH_ISS")
    aud = _env_or_fail("LOC_AUTH_AUD")
    kid = _env_or_fail("LOC_AUTH_KID")
    secret = _secret_bytes("LOC_AUTH_SECRET")
    bindings_hmac_key = _secret_bytes("LOC_BINDINGS_HMAC_KEY")
    authz_version = _int_env_or_fail("LOC_AUTHZ_VERSION")

    auth = security.AuthConfig(iss=iss, aud=aud, secret=secret, kid=kid)
    secrets = security.SingleKeySecrets(secret=secret, expected_kid=kid)
    revocation = security.NoRevocation()
    authz = security.StaticAuthz(version=authz_version)

    return create_app(
        dsn=dsn,
        auth=auth,
        secrets=secrets,
        revocation=revocation,
        authz=authz,
        bindings_hmac_key=bindings_hmac_key,
    )
