"""HS256 compact JWS 原語（純標準庫 hmac/hashlib/base64/json）。

為什麼純標準庫：本機 python 3.12.10、藍圖要求 3.14（TOOLCHAIN-E-DRIFT-001），
且 repo 刻意無 PyJWT/jose/cryptography（pyproject 僅 fastapi/pydantic/sqlalchemy/alembic）。
用標準庫實作 HS256，讓 final gate 的 G2 能在本機以 `python scripts/verify-auth.py` 實跑拒絕測試，
不觸發「改 pyproject→uv sync→3.14」的停損，也符合 repo 既有純標準庫驗收模式（verify-database.py）。

安全姿態：只接受 alg=HS256。alg=none 與任何非 HS256（含 alg-confusion：
把 RS256 公鑰當 HMAC 密鑰）一律在簽章比對前就被 alg 關卡擋掉。簽章比對用常數時間 compare_digest。
本檔只做 JWS 結構與簽章層；claims 的時間/發行者/對象/撤銷/authz_version 由 application 層判。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
from typing import Any, Callable

ALG = "HS256"


class JwsError(Exception):
    """JWS 結構或簽章層級錯誤。application 層會轉成 AUTH_TOKEN_INVALID。"""


def b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def b64url_decode(seg: str) -> bytes:
    # compact JWS 的 base64url 不得帶 padding，也不得出現標準 base64 的 '+' '/'。
    if not isinstance(seg, str) or seg == "":
        raise JwsError("空的 base64url 段")
    if "=" in seg or "+" in seg or "/" in seg:
        raise JwsError("base64url 段含非法字元")
    pad = "=" * (-len(seg) % 4)
    try:
        return base64.urlsafe_b64decode(seg + pad)
    except Exception as exc:  # noqa: BLE001
        raise JwsError("base64url 解碼失敗: %s" % exc) from exc


def _canon(obj: dict) -> bytes:
    # 決定性序列化：排序鍵、無多餘空白。簽章輸入穩定、可重現。
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False, sort_keys=True).encode("utf-8")


def hmac_sha256(signing_input: bytes, secret: bytes) -> bytes:
    return hmac.new(secret, signing_input, hashlib.sha256).digest()


def sign(header: dict, payload: dict, secret: bytes) -> str:
    """以 HS256 簽發。固定寫 alg=HS256（忽略呼叫端塞的其他 alg），typ 預設 JWT。"""
    head = dict(header)
    head["alg"] = ALG
    head.setdefault("typ", "JWT")
    seg_h = b64url_encode(_canon(head))
    seg_p = b64url_encode(_canon(payload))
    seg_s = b64url_encode(hmac_sha256(("%s.%s" % (seg_h, seg_p)).encode("ascii"), secret))
    return "%s.%s.%s" % (seg_h, seg_p, seg_s)


def split(token: str) -> tuple[str, str, str]:
    if not isinstance(token, str) or token.count(".") != 2:
        raise JwsError("token 不是三段 compact JWS")
    seg_h, seg_p, seg_s = token.split(".")
    return seg_h, seg_p, seg_s


def parse_json_segment(seg: str, what: str) -> dict:
    # A 修補：base64 解碼後可能不是合法 JSON（JSONDecodeError）或非 UTF-8（UnicodeDecodeError）。
    # 這些都屬「結構層」錯誤，必須統一轉成 JwsError，才能由 application 層收斂為 401，
    # 不可讓 JSONDecodeError/UnicodeDecodeError 逸出造成 HTTP 500。
    raw = b64url_decode(seg)
    try:
        obj = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:  # JSONDecodeError 是 ValueError 子類
        raise JwsError("%s 不是合法 JSON: %s" % (what, exc)) from exc
    if not isinstance(obj, dict):
        raise JwsError("%s 不是 JSON 物件" % what)
    return obj


def alg_of(header: dict) -> Any:
    return header.get("alg")


def verify_signature(seg_h: str, seg_p: str, seg_s: str, secret: bytes) -> bool:
    expected = hmac_sha256(("%s.%s" % (seg_h, seg_p)).encode("ascii"), secret)
    try:
        got = b64url_decode(seg_s)
    except JwsError:
        return False
    return hmac.compare_digest(expected, got)


def decode_verify(token: str, resolve_secret: Callable[[dict], bytes]) -> tuple[dict, dict]:
    """嚴格路徑（production 用）：驗 alg＋簽章後回 (header, payload)。

    resolve_secret 吃「未驗證的 header」挑密鑰（依 kid）；kid 錯→密鑰錯→簽章不符→拒絕。
    alg 非 HS256（含 none）→ 在比對簽章前就拋 JwsError。
    """
    seg_h, seg_p, seg_s = split(token)
    header = parse_json_segment(seg_h, "header")
    if alg_of(header) != ALG:
        raise JwsError("alg 必須是 HS256，收到 %r" % alg_of(header))
    secret = resolve_secret(header)
    if not verify_signature(seg_h, seg_p, seg_s, secret):
        raise JwsError("簽章不符")
    payload = parse_json_segment(seg_p, "payload")
    return header, payload
