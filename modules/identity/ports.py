"""identity 對外 port 介面（seam）。

這些 Protocol 讓 verifier 不綁死實作：
- OIDC/test issuer 的密鑰來源（R2 的本地 test issuer、日後真 IdP 的 JWKS 都實作 SecretResolver）。
- 時鐘、撤銷名單、authz_version 權威值（R2/R3 會由 DB adapter 實作；R1 用記憶體假件測）。

純 typing.Protocol，不依賴第三方；禁止跨模組直接改別人的表（跨模組只經 application 或 outbox）。
"""
from __future__ import annotations

from typing import Protocol


class Clock(Protocol):
    def now_epoch(self) -> int:
        """現在的 Unix epoch 秒。"""
        ...


class SecretResolver(Protocol):
    def secret_for(self, header: dict) -> bytes:
        """依（未驗證的）JWS header 的 kid 取 HS256 密鑰；kid 未知應回不可用密鑰或拋錯。"""
        ...


class RevocationChecker(Protocol):
    def is_revoked(self, sid: str, jti: str) -> bool:
        """session（sid）或該 token（jti）是否已撤銷（logout/revoke/refresh reuse→family revoke）。"""
        ...


class AuthzVersionProvider(Protocol):
    def current_authz_version(self, *, installation_id: str, tenant_id: str, membership_id: str) -> int:
        """該 membership 當前權威 authz_version；比 token 內的新即代表 token 已失效。"""
        ...
