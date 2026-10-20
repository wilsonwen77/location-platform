"""本地測試 IdP（test issuer）。

只建本地 test issuer、不建完整商業 IdP 後台（10_六天第一階段施工計畫.md:29、DG-IDP-001）。
以 HS256 簽發「帶單一 ActiveContext」的 access token。真 IdP 日後經 OIDC adapter port 置換，不動介面。
純標準庫（dataclasses），簽章委由 jws。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from . import jws


@dataclass(frozen=True)
class IssuerConfig:
    iss: str
    aud: str
    secret: bytes
    kid: str
    access_ttl_seconds: int = 600  # 10 分鐘 POC（13_規劃版缺口關閉對照.md:58）


class LocalTestIssuer:
    def __init__(self, config: IssuerConfig, now_epoch: Callable[[], int]) -> None:
        self._c = config
        self._now = now_epoch

    def mint_access_token(
        self, *, sub: str, sid: str, jti: str, installation_id: str, brand_id: str,
        tenant_id: str, active_context_id: str, organization_id: str, membership_id: str,
        authz_version: int, acr: str = "urn:loc:aal1", amr: Optional[list] = None,
    ) -> str:
        now = self._now()
        claims = {
            "iss": self._c.iss, "aud": self._c.aud, "sub": sub, "jti": jti, "sid": sid,
            "iat": now, "nbf": now, "exp": now + self._c.access_ttl_seconds,
            "installation_id": installation_id, "brand_id": brand_id, "tenant_id": tenant_id,
            "active_context_id": active_context_id, "organization_id": organization_id,
            "membership_id": membership_id, "authz_version": authz_version,
            "acr": acr, "amr": amr if amr is not None else ["pwd"],
        }
        return jws.sign({"kid": self._c.kid}, claims, self._c.secret)
