"""identity 應用層用例：驗證 access token → VerifiedPrincipal。

編排 jws（alg＋簽章）＋ domain（claims 型別/iss/aud/exp/nbf/authz_version）＋ ports（時鐘/密鑰/撤銷/authz）。
跨模組只經此層或 outbox event。

mutation 支援：每一道關卡都掛在 Checks 旗標上，production 以 ALL_ON 呼叫（全開）。
測試做 mutation 時關掉某一道，證明對應的惡意 token 會「本來被擋、關掉後變通過」＝該關卡是承重判斷。
關閉旗標只供測試，不改變 production 行為。
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from . import domain, jws
from .domain import AuthError, DenyReason, TokenClaims
from .ports import AuthzVersionProvider, Clock, RevocationChecker, SecretResolver


@dataclass(frozen=True)
class Checks:
    alg: bool = True
    signature: bool = True
    required: bool = True
    iss: bool = True
    aud: bool = True
    exp: bool = True
    nbf: bool = True
    iat: bool = True
    context_ids: bool = True
    revoked: bool = True
    authz_version: bool = True


ALL_ON = Checks()


@dataclass(frozen=True)
class VerifiedPrincipal:
    """驗證通過後的主體＋單一 ActiveContext 投影。供 middleware 注入 SET LOCAL app.*（R2）。"""

    claims: TokenClaims

    @property
    def installation_id(self) -> str:
        return self.claims.installation_id

    @property
    def tenant_id(self) -> str:
        return self.claims.tenant_id

    @property
    def user_id(self) -> str:
        # RLS 的 app.user_id＝principal UUID。POC 契約：本地 test issuer 的 `sub` 直接攜帶
        # principals.id（UUID）；真實 OIDC 的字串 subject 由 OIDC adapter 先映射成 principal UUID
        # 再簽發（見 domain.check_context_uuids）。驗證層已保證 sub 為合法 UUID。
        return self.claims.sub

    @property
    def active_context_id(self) -> str:
        return self.claims.active_context_id


def verify_access_token(
    token: str,
    *,
    expected_iss: str,
    expected_aud: str,
    secrets: SecretResolver,
    clock: Clock,
    revocation: RevocationChecker,
    authz: AuthzVersionProvider,
    leeway_seconds: int = 0,
    checks: Checks = ALL_ON,
) -> VerifiedPrincipal:
    if not isinstance(token, str) or token == "":
        raise AuthError(domain.AUTH_TOKEN_MISSING, DenyReason.MALFORMED, "缺 token")

    # 1) 結構 + alg + 簽章（jws 層）
    try:
        seg_h, seg_p, seg_s = jws.split(token)
        header = jws.parse_json_segment(seg_h, "header")
        if checks.alg and jws.alg_of(header) != jws.ALG:
            raise AuthError(domain.AUTH_TOKEN_INVALID, DenyReason.BAD_ALG,
                            "alg 必須是 HS256，收到 %r" % jws.alg_of(header))
        secret = secrets.secret_for(header)
        if checks.signature and not jws.verify_signature(seg_h, seg_p, seg_s, secret):
            raise AuthError(domain.AUTH_TOKEN_INVALID, DenyReason.BAD_SIGNATURE, "簽章不符")
        payload = jws.parse_json_segment(seg_p, "payload")
    except jws.JwsError as exc:
        raise AuthError(domain.AUTH_TOKEN_INVALID, DenyReason.MALFORMED, str(exc)) from exc

    # 2) claims 型別/完整性
    if checks.required:
        claims = TokenClaims.parse(payload)
    else:
        # mutation：跳過必填/型別檢查時，仍需能取得可用的 claims 物件做後續關卡。
        claims = _lenient_parse(payload)

    now = clock.now_epoch()
    # 3) 發行者 / 對象
    if checks.iss:
        domain.check_issuer(claims, expected_iss)
    if checks.aud:
        domain.check_audience(claims, expected_aud)
    # 4) 時間窗
    if checks.exp:
        domain.check_not_expired(claims, now, leeway_seconds)
    if checks.nbf:
        domain.check_not_before(claims, now, leeway_seconds)
    if checks.iat:
        domain.check_issued_at(claims, now, leeway_seconds)
    # 4b) 情境 id 須為 UUID（fail-closed，避免下游 ValueError→500）
    if checks.context_ids:
        domain.check_context_uuids(claims)
    # 5) 撤銷（logout/revoke/refresh reuse→family revoke）
    if checks.revoked and revocation.is_revoked(claims.sid, claims.jti):
        raise AuthError(domain.AUTH_TOKEN_INVALID, DenyReason.REVOKED, "session/token 已撤銷")
    # 6) authz_version 撤銷（epoch bump）
    if checks.authz_version:
        current = authz.current_authz_version(
            installation_id=claims.installation_id, tenant_id=claims.tenant_id,
            membership_id=claims.membership_id,
        )
        domain.check_authz_version(claims, current)

    return VerifiedPrincipal(claims=claims)


def _lenient_parse(payload: dict) -> TokenClaims:
    """mutation（required=False）專用：盡量用 payload 值、缺的補預設，不因缺漏/型別而拒。
    只在測試關閉 required 關卡時走到；production 永遠走嚴格 TokenClaims.parse。"""
    def s(name: str) -> str:
        v = payload.get(name, "")
        return v if isinstance(v, str) else ""

    def i(name: str) -> int:
        v = payload.get(name, 0)
        return v if isinstance(v, int) and not isinstance(v, bool) else 0

    aud = payload.get("aud", "")
    amr = payload.get("amr", [])
    return TokenClaims(
        iss=s("iss"), aud=aud, sub=s("sub"), jti=s("jti"), sid=s("sid"),
        iat=i("iat"), nbf=i("nbf"), exp=i("exp"),
        installation_id=s("installation_id"), brand_id=s("brand_id"), tenant_id=s("tenant_id"),
        active_context_id=s("active_context_id"), organization_id=s("organization_id"),
        membership_id=s("membership_id"), authz_version=i("authz_version"), acr=s("acr"),
        amr=amr if isinstance(amr, list) else [],
    )


def without_check(name: str) -> Checks:
    """測試輔助：回傳只關掉指定關卡的 Checks。"""
    return replace(ALL_ON, **{name: False})
