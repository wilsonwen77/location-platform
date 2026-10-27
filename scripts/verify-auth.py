#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T04 R1 認證驗收器（JWT verifier 拒絕測試＋mutation）。

純標準庫、零第三方依賴：直接 import modules.identity 的 verifier（純標準庫），
本機 python 3.12.10 可跑，供 final gate 的 G2 以 `python scripts/verify-auth.py` 實跑。
退出碼：全 PASS=0；任一 FAIL=1（fail-closed）。

涵蓋面（意圖:31-34 / 11 任務卡:41）：
- ALLOW：合法 token → 通過、投影出 ActiveContext。
- DENY：alg=none、錯 iss、錯 aud、過期、future nbf、revoked、舊 authz_version（7 道紅線）。
- 額外 fail-closed：竄改簽章、缺 claim、兩段式 token。
- MUTATION（L 級）：逐道關卡關閉，證明「本來擋、關掉變通過」＝該關卡承重。
"""
import os
import sys
import time
from pathlib import Path

# 主動把輸出設 UTF-8：Windows cp950/GBK 主控台或被重導時印中文不致假性失敗
# （final gate 重跑不帶 PYTHONIOENCODING）。
for _stream in ("stdout", "stderr"):
    try:
        getattr(sys, _stream).reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

HERE = Path(__file__).resolve().parent
PLATFORM_ROOT = HERE.parent
# 讓 `import modules.identity...` 可用（modules 是 platform 根下的套件）。
sys.path.insert(0, str(PLATFORM_ROOT))

from scripts.evidence_output import EvidencePublishError, publish_evidence_text  # noqa: E402
from modules.identity import jws  # noqa: E402
from modules.identity.application import (  # noqa: E402
    ALL_ON, verify_access_token, without_check,
)
from modules.identity.domain import AuthError  # noqa: E402

# ── 固定測試參數（test issuer 密鑰僅供本地驗收） ──────────────────
ISS = "https://local-test-issuer.location.test"
AUD = "location-api"
SECRET = b"t04-r1-local-test-issuer-hs256-secret-DO-NOT-USE-IN-PROD"
KID = "t04-test-key-1"
NOW = 1_760_000_000
CURRENT_AUTHZ = 7

INST = "11111111-1111-1111-1111-111111111111"
TENANT = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
SUB = "55555555-5555-5555-5555-555555555555"
SID = "99999999-9999-9999-9999-999999999999"
ACTIVE_CTX = "cccccccc-cccc-cccc-cccc-cccccccccccc"


def valid_claims() -> dict:
    return {
        "iss": ISS, "aud": AUD, "sub": SUB, "jti": "jti-0000-0001", "sid": SID,
        "iat": NOW - 60, "nbf": NOW - 60, "exp": NOW + 600,  # 10 分鐘 POC
        "installation_id": INST, "brand_id": "brand-1", "tenant_id": TENANT,
        "active_context_id": ACTIVE_CTX, "organization_id": "org-1", "membership_id": "mem-1",
        "authz_version": CURRENT_AUTHZ, "acr": "urn:loc:aal1", "amr": ["pwd"],
    }


def mint(claim_overrides=None, drop=None) -> str:
    claims = valid_claims()
    if claim_overrides:
        claims.update(claim_overrides)
    if drop:
        for k in drop:
            claims.pop(k, None)
    return jws.sign({"kid": KID}, claims, SECRET)


def craft_alg_none(with_valid_sig: bool) -> str:
    """手工組 alg=none token。with_valid_sig=True 時第三段放「對 h.p 的合法 HS256 簽章」，
    用來證明 alg 關卡獨立於簽章關卡（alg 關掉→簽章過→被接受）。"""
    seg_h = jws.b64url_encode(jws._canon({"alg": "none", "typ": "JWT", "kid": KID}))
    seg_p = jws.b64url_encode(jws._canon(valid_claims()))
    if with_valid_sig:
        seg_s = jws.b64url_encode(jws.hmac_sha256(("%s.%s" % (seg_h, seg_p)).encode("ascii"), SECRET))
    else:
        seg_s = ""
    return "%s.%s.%s" % (seg_h, seg_p, seg_s)


def tamper_sig(token: str) -> str:
    seg_h, seg_p, seg_s = token.split(".")
    flipped = ("A" if seg_s[-1] != "A" else "B")
    return "%s.%s.%s" % (seg_h, seg_p, seg_s[:-1] + flipped)


def craft_malformed_header() -> str:
    """header 段 base64 合法但解碼後不是 JSON（A 修補：應轉 MALFORMED/401，不得 JSONDecodeError 崩潰）。"""
    seg_h = jws.b64url_encode(b"not-json-at-all")
    seg_p = jws.b64url_encode(jws._canon(valid_claims()))
    seg_s = jws.b64url_encode(jws.hmac_sha256(("%s.%s" % (seg_h, seg_p)).encode("ascii"), SECRET))
    return "%s.%s.%s" % (seg_h, seg_p, seg_s)


# ── 假件（R1 無 DB；R2/R3 改為 DB adapter） ───────────────────────
class FakeClock:
    def __init__(self, now): self._now = now
    def now_epoch(self): return self._now


class StaticSecrets:
    def secret_for(self, header): return SECRET  # 單一測試密鑰


class FakeRevocation:
    def __init__(self, revoked_sids=(), revoked_jtis=()):
        self._sids = set(revoked_sids)
        self._jtis = set(revoked_jtis)
    def is_revoked(self, sid, jti): return sid in self._sids or jti in self._jtis


class FakeAuthz:
    def __init__(self, current): self._current = current
    def current_authz_version(self, **kw): return self._current


def _kw(revocation=None, authz=None):
    return dict(
        expected_iss=ISS, expected_aud=AUD, secrets=StaticSecrets(),
        clock=FakeClock(NOW), revocation=revocation or FakeRevocation(),
        authz=authz or FakeAuthz(CURRENT_AUTHZ),
    )


results = []  # (name, ok, detail)


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (" :: " + detail) if detail else ""), flush=True)


def _denies(token, checks, revocation=None, authz=None) -> tuple[bool, str]:
    try:
        verify_access_token(token, checks=checks, **_kw(revocation, authz))
        return False, "未拒絕（接受了）"
    except AuthError as e:
        return True, e.reason


def _accepts(token, checks, revocation=None, authz=None) -> tuple[bool, str]:
    try:
        p = verify_access_token(token, checks=checks, **_kw(revocation, authz))
        return True, "principal tenant=%s ctx=%s" % (p.tenant_id, p.active_context_id)
    except AuthError as e:
        return False, "被拒：" + e.reason


def expect_accept(name, token, revocation=None, authz=None):
    ok, detail = _accepts(token, ALL_ON, revocation, authz)
    record(name, ok, detail)


def expect_deny(name, token, revocation=None, authz=None):
    denied, detail = _denies(token, ALL_ON, revocation, authz)
    record(name, denied, detail)


def expect_mutation(name, token, guard, revocation=None, authz=None):
    """關卡承重證明：ALL_ON 時被拒；關掉該關卡時被接受。兩者都成立才 PASS。"""
    denied_on, r_on = _denies(token, ALL_ON, revocation, authz)
    accepted_off, r_off = _accepts(token, without_check(guard), revocation, authz)
    record("MUTATION[%s] %s" % (guard, name), denied_on and accepted_off,
           "開關閉=被拒(%s) / 關閉該關卡=接受(%s)" % (r_on, r_off if accepted_off else "仍被拒:" + r_off))


def main() -> int:
    revoked = FakeRevocation(revoked_sids=(SID,))

    # ── ALLOW ──
    expect_accept("ALLOW 合法 token 通過並投影 ActiveContext", mint())

    # ── 7 道紅線 DENY（意圖:31） ──
    expect_deny("DENY alg=none（無簽章）", craft_alg_none(with_valid_sig=False))
    expect_deny("DENY 錯 iss", mint({"iss": "https://evil-issuer.example"}))
    expect_deny("DENY 錯 aud", mint({"aud": "some-other-api"}))
    expect_deny("DENY 過期 exp", mint({"exp": NOW - 1}))
    expect_deny("DENY future nbf", mint({"nbf": NOW + 600}))
    expect_deny("DENY iat 在未來（F8）", mint({"iat": NOW + 300}))
    expect_deny("DENY token 壽命超過上限（F8）", mint({"exp": NOW + 7200}))
    expect_deny("DENY revoked（sid 在撤銷名單）", mint(), revocation=revoked)
    expect_deny("DENY 舊 authz_version", mint({"authz_version": CURRENT_AUTHZ - 1}))

    # ── 額外 fail-closed ──
    expect_deny("DENY 竄改簽章", tamper_sig(mint()))
    expect_deny("DENY 缺 claim（acr）", mint(drop=["acr"]))
    expect_deny("DENY 兩段式 token（無簽章段）", mint().rsplit(".", 1)[0])
    expect_deny("DENY alg-confusion：alg=none 但帶合法 HS256 簽章", craft_alg_none(with_valid_sig=True))
    expect_deny("DENY 畸形 JWS header（非 JSON）轉 401 不崩潰（A）", craft_malformed_header())
    expect_deny("DENY sub 非 UUID（B，fail-closed 非 500）", mint({"sub": "not-a-uuid"}))

    # ── MUTATION（L 級：逐關卡承重證明） ──
    expect_mutation("alg 關卡", craft_alg_none(with_valid_sig=True), "alg")
    expect_mutation("簽章關卡", tamper_sig(mint()), "signature")
    expect_mutation("必填/型別關卡", mint(drop=["acr"]), "required")
    expect_mutation("iss 關卡", mint({"iss": "https://evil-issuer.example"}), "iss")
    expect_mutation("aud 關卡", mint({"aud": "some-other-api"}), "aud")
    expect_mutation("exp 關卡", mint({"exp": NOW - 1}), "exp")
    expect_mutation("nbf 關卡", mint({"nbf": NOW + 600}), "nbf")
    expect_mutation("iat/時間窗關卡（F8）", mint({"iat": NOW + 300}), "iat")
    expect_mutation("情境 UUID 關卡（B）", mint({"sub": "not-a-uuid"}), "context_ids")
    expect_mutation("revoked 關卡", mint(), "revoked", revocation=revoked)
    expect_mutation("authz_version 關卡", mint({"authz_version": CURRENT_AUTHZ - 1}), "authz_version")

    ok = all(r[1] for r in results)
    summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                        for n, o, d in results)
    summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for r in results if r[1]), len(results))

    out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-T04" / "commands" / "verify-auth-summary.txt"
    try:
        publish_evidence_text(
            out_f,
            summary + "\n產生時間(本機)：" + time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            evidence_root=PLATFORM_ROOT / "qf" / "evidence",
        )
    except EvidencePublishError as e:
        print("WARN 無法寫 summary: %s" % e, file=sys.stderr)
        ok = False

    print("\n" + summary, flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
