#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T04 R3 session 生命週期驗收：refresh rotation / reuse→family revoke / logout / context switch。

純標準庫、無 docker：直接對 SessionService（記憶體 store）跑 allow/deny/mutation。
退出碼：全 PASS=0；任一 FAIL=1。
"""
import itertools
import sys
import threading
from pathlib import Path

for _stream in ("stdout", "stderr"):
    try:
        getattr(sys, _stream).reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

HERE = Path(__file__).resolve().parent
PLATFORM_ROOT = HERE.parents[2]
sys.path.insert(0, str(PLATFORM_ROOT))

from scripts.evidence_output import EvidencePublishError, publish_evidence_text  # noqa: E402
from modules.identity.domain import AuthError  # noqa: E402
from modules.identity.session import InMemoryStores, SessionService  # noqa: E402

results = []


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (" :: " + detail) if detail else ""), flush=True)


def make_service():
    counter = itertools.count(1)
    stores = InMemoryStores()
    svc = SessionService(stores, new_jti=lambda: "rjti-%d" % next(counter))
    return svc, stores


def main():
    SID = "sess-1"

    # ALLOW：rotate 以最新 jti → 發新 jti、family 未撤銷
    svc, stores = make_service()
    svc.start(SID, "rjti-0")
    new1 = svc.rotate(SID, "rjti-0")
    record("ALLOW rotate 正常旋轉發新 refresh jti", new1 != "rjti-0" and not stores.is_revoked(SID, ""),
           "new=%s" % new1)

    # DENY reuse：旋轉後再用舊 jti → 整個 family revoke，新舊皆失效
    svc, stores = make_service()
    svc.start(SID, "rjti-0")
    n1 = svc.rotate(SID, "rjti-0")
    reuse_denied = False
    try:
        svc.rotate(SID, "rjti-0")  # 用舊的（reuse）
    except AuthError as e:
        reuse_denied = (e.reason == "REVOKED")
    family_dead = stores.is_revoked(SID, "")
    # 連「原本最新」的 n1 現在也不能再旋轉
    n1_dead = False
    try:
        svc.rotate(SID, n1)
    except AuthError:
        n1_dead = True
    record("DENY refresh reuse → 整個 family revoke（新舊皆死）",
           reuse_denied and family_dead and n1_dead,
           "reuse_denied=%s family_dead=%s n1_dead=%s" % (reuse_denied, family_dead, n1_dead))

    # logout/revoke：登出後 session 視為撤銷
    svc, stores = make_service()
    svc.start(SID, "rjti-0")
    svc.logout(SID)
    record("logout → session 撤銷", stores.is_revoked(SID, "any-jti"))

    # context switch：舊 sid 撤銷、新 sid 可正常旋轉
    svc, stores = make_service()
    svc.start("old-sid", "rjti-0")
    svc.switch_context("old-sid", "new-sid", "rjti-new-0")
    old_dead = stores.is_revoked("old-sid", "")
    new_ok = svc.rotate("new-sid", "rjti-new-0") != "rjti-new-0" and not stores.is_revoked("new-sid", "")
    record("context switch → 舊 sid 撤銷、新 sid 可用", old_dead and new_ok,
           "old_dead=%s new_ok=%s" % (old_dead, new_ok))

    # MUTATION：關閉 reuse 偵測 → 舊 jti 被接受（證明 reuse 偵測承重）
    svc, stores = make_service()
    svc.start(SID, "rjti-0")
    svc.rotate(SID, "rjti-0")  # → 最新變 rjti-1
    denied_on = False
    try:
        svc.rotate(SID, "rjti-0")  # 偵測開：reuse 被擋
    except AuthError:
        denied_on = True
    svc2, stores2 = make_service()
    svc2.start(SID, "rjti-0")
    svc2.rotate(SID, "rjti-0")
    accepted_off = False
    try:
        svc2.rotate(SID, "rjti-0", detect_reuse=False)  # 偵測關：舊 jti 被接受
        accepted_off = not stores2.is_revoked(SID, "")
    except AuthError:
        accepted_off = False
    record("MUTATION reuse 偵測承重（開=擋/關=接受）", denied_on and accepted_off,
           "denied_on=%s accepted_off=%s" % (denied_on, accepted_off))

    # F4：併發重放。多執行緒同時以同一舊 jti rotate → 原子 CAS 下只能一條成功，
    # 其餘視為 reuse → 整個 family 撤銷（fail-closed）。修補前（讀-比-寫非原子）可多條成功、family 不撤銷。
    svc, stores = make_service()
    svc.start(SID, "rjti-0")
    N = 16
    barrier = threading.Barrier(N)
    successes = []
    errors = []
    succ_lock = threading.Lock()

    def worker():
        barrier.wait()  # 盡量讓所有執行緒同時進入 rotate
        try:
            res = svc.rotate(SID, "rjti-0")
            with succ_lock:
                successes.append(res)
        except AuthError:
            with succ_lock:
                errors.append(1)

    threads = [threading.Thread(target=worker) for _ in range(N)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    family_revoked_after = stores.is_revoked(SID, "")
    # 承重判準：至多一條成功（不得多條重放成功），且剩餘皆被擋、family 已撤銷。
    record("F4 併發重放：原子 CAS 下至多一條成功且 family 撤銷",
           len(successes) <= 1 and len(errors) == N - len(successes) and family_revoked_after,
           "successes=%d errors=%d family_revoked=%s" % (len(successes), len(errors), family_revoked_after))

    # F4(R3)：Codex R2 PARTIAL 的關鍵——鎖必須屬 store，否則「兩個 SessionService 共用同一 store」
    # 仍會雙雙旋轉成功。此處用兩個 service 共用一個 InMemoryStores 併發 rotate 同一舊 jti。
    shared = InMemoryStores()
    counter2 = itertools.count(1)
    svc_a = SessionService(shared, new_jti=lambda: "A-%d" % next(counter2))
    svc_b = SessionService(shared, new_jti=lambda: "B-%d" % next(counter2))
    shared_sid = "shared-sess"
    svc_a.start(shared_sid, "rjti-0")
    succ2 = []
    err2 = []
    lk2 = threading.Lock()
    b2 = threading.Barrier(2)

    def race(svc):
        b2.wait()
        try:
            r = svc.rotate(shared_sid, "rjti-0")
            with lk2:
                succ2.append(r)
        except AuthError:
            with lk2:
                err2.append(1)

    ts = [threading.Thread(target=race, args=(svc_a,)), threading.Thread(target=race, args=(svc_b,))]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    shared_revoked = shared.is_revoked(shared_sid, "")
    record("F4(R3) 兩個 service 共用同一 store 併發→仍至多一條成功、family 撤銷",
           len(succ2) <= 1 and shared_revoked,
           "successes=%d errors=%d family_revoked=%s" % (len(succ2), len(err2), shared_revoked))

    ok = all(r[1] for r in results)
    summary = "\n".join("[%s] %s%s" % ("PASS" if o else "FAIL", n, (" :: " + d) if d else "")
                        for n, o, d in results)
    summary += "\n==== 總結 %d/%d PASS ====\n" % (sum(1 for x in results if x[1]), len(results))
    out_f = PLATFORM_ROOT / "qf" / "evidence" / "PLATFORM-T04" / "commands" / "verify-auth-session-summary.txt"
    try:
        publish_evidence_text(
            out_f,
            summary,
            evidence_root=PLATFORM_ROOT / "qf" / "evidence",
        )
    except EvidencePublishError as e:
        print("WARN 無法寫 summary: %s" % e, file=sys.stderr)
        ok = False
    print("\n" + summary, flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
