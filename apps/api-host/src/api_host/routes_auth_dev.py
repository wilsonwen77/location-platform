"""T11 dev 登入端點（PLATFORM-T11-DEV-LOGIN）。

目的：讓 web-console 在 dev/demo 可「選示範帳號一鍵登入」，後端用現有本地測試 issuer
（modules/identity/issuer.LocalTestIssuer）簽發短效 token，取代手貼 JWT。

紅線/護欄：
 - 僅在環境變數 LOC_ENABLE_DEV_LOGIN=="1" 時註冊；預設 off → 端點不存在(404)，與正式一致不洩漏。
 - 只用注入的 app.state.auth（iss/aud/secret/kid）＝測試 issuer 密鑰；不建商業 IdP(DG-IDP-001)。
 - 示範帳號必須對應 DB 已 seed 的 principal＋active_context，否則簽出的 token 過不了 /v1/me（誠實：不造假身分）。
 - 不改 schema、不改 /v1/me 契約、不改 token 驗證邏輯。
"""
from __future__ import annotations

import os
import uuid

from fastapi import HTTPException
from pydantic import BaseModel

from modules.identity.issuer import IssuerConfig, LocalTestIssuer

# 示範帳號名冊：對應 scripts/dev_safety_console.py 的 seed（Alice / 租戶 A）。
# 新增示範帳號時，DB 必須同步 seed 對應 principal + active_context，否則 /v1/me 會擋（fail-closed）。
DEV_ROSTER: dict[str, dict] = {
    "alice": {
        "display_name": "Alice（示範：租戶 A）",
        "sub": "a0000000-0000-0000-0000-0000000000a1",
        "installation_id": "11111111-1111-1111-1111-111111111111",
        "tenant_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        "active_context_id": "c0000000-0000-0000-0000-0000000a0001",
        "brand_id": "brand-1",
        "organization_id": "org-1",
        "membership_id": "mem-A",
        "authz_version": 7,
    },
}


class DevLoginRequest(BaseModel):
    username: str


def _enabled() -> bool:
    return os.environ.get("LOC_ENABLE_DEV_LOGIN") == "1"


def register_dev_login_routes(app) -> None:
    """旗標 on 才註冊；off 時完全不掛路由（404）。"""
    if not _enabled():
        return

    @app.get("/v1/auth/dev-login/users")
    def dev_login_users():
        return {
            "users": [
                {"username": k, "display_name": v["display_name"]}
                for k, v in DEV_ROSTER.items()
            ]
        }

    @app.post("/v1/auth/dev-login")
    def dev_login(body: DevLoginRequest):
        cfg = app.state.auth
        if cfg is None:
            raise HTTPException(status_code=503, detail="auth 未設定；dev-login 不可用")
        entry = DEV_ROSTER.get(body.username)
        if entry is None:
            raise HTTPException(status_code=400, detail="未知的示範帳號")
        issuer = LocalTestIssuer(
            IssuerConfig(iss=cfg.iss, aud=cfg.aud, secret=cfg.secret, kid=cfg.kid),
            now_epoch=app.state.clock.now_epoch,
        )
        token = issuer.mint_access_token(
            sub=entry["sub"],
            sid="s-dev-" + uuid.uuid4().hex[:8],
            jti="j-" + uuid.uuid4().hex[:8],
            installation_id=entry["installation_id"],
            brand_id=entry["brand_id"],
            tenant_id=entry["tenant_id"],
            active_context_id=entry["active_context_id"],
            organization_id=entry["organization_id"],
            membership_id=entry["membership_id"],
            authz_version=entry["authz_version"],
        )
        return {"token": token, "token_type": "Bearer", "username": body.username}
