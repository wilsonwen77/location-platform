"""Session 生命週期：refresh rotation（reuse→family revoke）、logout/revoke、context switch。

依 13_規劃版缺口關閉對照.md:58：access token 10 分 POC；refresh rotation，reuse 則整個 family revoke；
context switch 後舊 session 線（WS/cache/預簽 URL/recent search）失效——此處以「撤銷舊 sid」表示其 token 線失效。

因不加 migration 0007（與 T03 accepted 測試 t03-acceptance.test.mjs:33-35 衝突，見 Living Spec F），
refresh_token_families 不落 DB；本輪以 port 抽象（RefreshStore/RevocationStore），提供記憶體實作供測試/POC，
DB 持久化列殘留。純標準庫（dataclasses/typing）。
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Callable, Optional, Protocol

from .domain import AUTH_TOKEN_INVALID, AuthError, DenyReason


@dataclass
class RefreshRecord:
    family_id: str          # = sid；一個 session 一個 refresh family
    current_jti: str        # 目前唯一有效的 refresh jti
    generation: int = 0
    revoked: bool = False


class RefreshStore(Protocol):
    def get(self, family_id: str) -> Optional[RefreshRecord]: ...
    def put(self, rec: RefreshRecord) -> None: ...
    def try_rotate(self, sid: str, presented_jti: str, new_jti: str, detect_reuse: bool = True) -> str:
        """原子 CAS：'ok' / 'reuse'（已撤銷 family）/ 'revoked'。"""
        ...


class RevocationStore(Protocol):
    def is_revoked(self, sid: str, jti: str) -> bool: ...
    def revoke_session(self, sid: str) -> None: ...


@dataclass
class InMemoryStores:
    """同時實作 RefreshStore 與 RevocationStore 的記憶體件（測試/POC）。

    F4 修補：原子 compare-and-swap 的鎖屬於 **store**（非個別 SessionService）。兩個 service
    共用同一 store 時，所有旋轉都序列化在這把鎖下，杜絕「兩條併發 rotate 讀到相同 current_jti
    雙雙成功」。DB 實作日後以條件式 `UPDATE ... WHERE current_jti=:p AND NOT revoked RETURNING`
    或列鎖達成同一語意（持久化受 T03 鎖限制，列殘留）。
    """

    refresh: dict = field(default_factory=dict)
    revoked_sids: set = field(default_factory=set)
    _lock: "threading.RLock" = field(default_factory=threading.RLock, repr=False, compare=False)

    def get(self, family_id: str) -> Optional[RefreshRecord]:
        return self.refresh.get(family_id)

    def put(self, rec: RefreshRecord) -> None:
        with self._lock:
            self.refresh[rec.family_id] = rec

    def is_revoked(self, sid: str, jti: str) -> bool:
        with self._lock:
            if sid in self.revoked_sids:
                return True
            rec = self.refresh.get(sid)
            return bool(rec and rec.revoked)

    def revoke_session(self, sid: str) -> None:
        with self._lock:
            self.revoked_sids.add(sid)
            rec = self.refresh.get(sid)
            if rec is not None:
                rec.revoked = True

    def try_rotate(self, sid: str, presented_jti: str, new_jti: str, detect_reuse: bool = True) -> str:
        """store 層原子 CAS：回傳 'ok'（已換成 new_jti）／'reuse'（偵測到重放，family 已撤銷）／
        'revoked'（family 不存在或已撤銷）。整段在 store 鎖內，跨 SessionService 併發亦安全。"""
        with self._lock:
            rec = self.refresh.get(sid)
            if rec is None or rec.revoked:
                return "revoked"
            if detect_reuse and presented_jti != rec.current_jti:
                rec.revoked = True
                self.revoked_sids.add(sid)
                return "reuse"
            rec.current_jti = new_jti
            rec.generation += 1
            return "ok"


class SessionService:
    """session 生命週期協調者。原子性由 **store**（RefreshStore.try_rotate）保證，
    故同一 store 被多個 SessionService 共用時仍安全（F4 修補）。"""

    def __init__(self, stores, new_jti: Callable[[], str]) -> None:
        self._s = stores
        self._new_jti = new_jti

    def start(self, sid: str, first_refresh_jti: str) -> None:
        self._s.put(RefreshRecord(family_id=sid, current_jti=first_refresh_jti, generation=0))

    def rotate(self, sid: str, presented_jti: str, *, detect_reuse: bool = True) -> str:
        """旋轉 refresh token。出示非最新 jti＝reuse → 整個 family revoke。
        實際的「比對後交換」交由 store 原子執行，併發下只有一條成功。"""
        new_jti = self._new_jti()
        outcome = self._s.try_rotate(sid, presented_jti, new_jti, detect_reuse)
        if outcome == "ok":
            return new_jti
        if outcome == "reuse":
            raise AuthError(AUTH_TOKEN_INVALID, DenyReason.REVOKED, "refresh reuse → 整個 family 撤銷")
        raise AuthError(AUTH_TOKEN_INVALID, DenyReason.REVOKED, "refresh family 不存在或已撤銷")

    def logout(self, sid: str) -> None:
        self._s.revoke_session(sid)

    def switch_context(self, old_sid: str, new_sid: str, first_refresh_jti: str) -> None:
        """切換 ActiveContext：撤銷舊 session 線、開新 session 線（新 context 一個 token）。"""
        self._s.revoke_session(old_sid)
        self._s.put(RefreshRecord(family_id=new_sid, current_jti=first_refresh_jti, generation=0))
