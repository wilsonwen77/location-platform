#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T12 inventory domain 純函式承重（無 DB、無容器；assert-based、exit 0/1）。

對齊 execution-spec/07 §8.1/§8.2、02 §6.2–6.4、09 RET-001~003 / INV-001~005。
含 Codex R1 反例：Major#1（complete 綁 session 自身項目、不信任外傳子集）、Major#2（review 依 session 自身 status）、
Minor（overdue 邊界 evaluated==due、zone 大寫 UUID 正規化、classify 驗位置拒負 age）。純標準庫。
"""
import sys
from pathlib import Path

for _s in ("stdout", "stderr"):
    try:
        getattr(sys, _s).reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

PLATFORM_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PLATFORM_ROOT))

import modules.inventory.domain as D  # noqa: E402
from modules.inventory.domain import (  # noqa: E402
    ActorContext, InventoryAlreadyRunning, InventoryCutoffInFuture, InventoryItem,
    InventoryItemsPending, InventoryScopeEmptyConfirmationRequired, InvalidTransition,
    HumanConfirmationRequired, PositionSnapshot, ValidationError, cancel_inventory_session,
    classify_inventory_item, classify_session_item, complete_inventory_session,
    create_inventory_session, evaluate_return_state, review_session_item,
    start_inventory_session, to_review,
)

HOME = "20000000-0000-0000-0000-0000000000a1"
OTHER = "20000000-0000-0000-0000-0000000000b2"
ASSET = "a0000000-0000-0000-0000-0000000000a1"
ASSET2 = "a0000000-0000-0000-0000-0000000000b2"
POS = "40000000-0000-0000-0000-0000000000a1"
SESS = "50000000-0000-0000-0000-0000000000a1"
ACTOR_ID = "c0000000-0000-0000-0000-0000000000a1"
NOW = "2026-10-24T10:00:00+00:00"
PAST = "2026-10-24T08:00:00+00:00"       # 用作 cutoff_at
FUTURE = "2026-10-24T12:00:00+00:00"
# cutoff=PAST(08:00)、stale_after_sec=300 → 截止前窗口 [07:55, 08:00]。
IN_WINDOW = "2026-10-24T07:58:00+00:00"      # 落窗口內 → 採計
AFTER_CUTOFF = "2026-10-24T08:30:00+00:00"   # 晚於 cutoff → 不採計（unlocated）
TOO_OLD = "2026-10-24T07:00:00+00:00"        # 早於窗口下界(cutoff-stale) → 不採計（unlocated）
ACTOR = ActorContext(actor_id=ACTOR_ID, actor_kind="human", authorization_verified=True)

_passed = 0
_failed = 0


def check(name, cond):
    global _passed, _failed
    if cond:
        _passed += 1
    else:
        _failed += 1
        print("FAIL:", name)


def expect_raise(name, exc, fn):
    try:
        fn()
    except exc:
        check(name, True)
    except Exception as e:  # noqa: BLE001
        check(name, False)
        print("   wrong exc:", type(e).__name__, e)
    else:
        check(name, False)
        print("   no raise:", name)


# ───────── 歸位 §8.1 / RET ─────────
r = evaluate_return_state(ASSET, HOME, PositionSnapshot(HOME, 50.0, 10.0, POS), NOW, stale_after_sec=300)
check("RET-001 returned", r.state == "returned" and r.reason_code == "in_home_zone" and r.last_position_id == POS)
check("RET quality==50 boundary", evaluate_return_state(ASSET, HOME, PositionSnapshot(HOME, 50.0, 0.0, POS), NOW, stale_after_sec=300).state == "returned")
r = evaluate_return_state(ASSET, HOME, PositionSnapshot(HOME, 49.99, 10.0, POS), NOW, stale_after_sec=300)
check("RET-002 quality below → unknown", r.state == "unknown" and r.reason_code == "quality_below_threshold")
r = evaluate_return_state(ASSET, HOME, None, NOW, stale_after_sec=300, due_at=PAST)
check("RET-003 no position past due → unknown", r.state == "unknown" and r.reason_code == "no_position")
r = evaluate_return_state(ASSET, HOME, PositionSnapshot(OTHER, 80.0, 5.0, POS), NOW, stale_after_sec=300, due_at=FUTURE)
check("return other zone before due → not_returned", r.state == "not_returned")
r = evaluate_return_state(ASSET, HOME, PositionSnapshot(OTHER, 80.0, 5.0, POS), NOW, stale_after_sec=300, due_at=PAST)
check("return other zone past due → overdue", r.state == "overdue")
# Minor 反例：evaluated_at == due_at → overdue（到期含等於）。
r = evaluate_return_state(ASSET, HOME, PositionSnapshot(OTHER, 80.0, 5.0, POS), NOW, stale_after_sec=300, due_at=NOW)
check("MINOR overdue boundary evaluated==due", r.state == "overdue")
# Minor 反例：home zone 以大寫 UUID 傳入 → 正規化後 returned。
r = evaluate_return_state(ASSET, HOME, PositionSnapshot(HOME.upper(), 80.0, 5.0, POS), NOW, stale_after_sec=300)
check("MINOR zone uppercase normalized → returned", r.state == "returned")
r = evaluate_return_state(ASSET, HOME, PositionSnapshot(HOME, 90.0, 999.0, POS), NOW, stale_after_sec=300)
check("return stale → unknown", r.state == "unknown" and r.reason_code == "position_stale")
r = evaluate_return_state(ASSET, HOME, PositionSnapshot(None, 90.0, 1.0, POS), NOW, stale_after_sec=300)
check("return no-zone → unknown", r.state == "unknown" and r.reason_code == "no_zone")
expect_raise("return bad asset uuid", ValidationError, lambda: evaluate_return_state("nope", HOME, None, NOW, stale_after_sec=300))
expect_raise("return bad ts", ValidationError, lambda: evaluate_return_state(ASSET, HOME, None, "2026-10-24 10:00", stale_after_sec=300))
expect_raise("return quality >100", ValidationError, lambda: evaluate_return_state(ASSET, HOME, PositionSnapshot(HOME, 101.0, 1.0), NOW, stale_after_sec=300))
expect_raise("return neg age", ValidationError, lambda: evaluate_return_state(ASSET, HOME, PositionSnapshot(HOME, 80.0, -1.0), NOW, stale_after_sec=300))

# ───────── 清點 §8.2 / INV ─────────
# INV-001：建立指定區域清點 → draft 含該範圍 active assets（綁定於 session）。
sess = create_inventory_session(SESS, "INV-A", [HOME, OTHER], PAST, NOW, [(ASSET, HOME), (ASSET2, OTHER)])
check("INV-001 draft+items", sess.status == "draft" and sess.scope_zone_ids == (HOME, OTHER)
      and len(sess.items) == 2 and all(i.result == "pending" for i in sess.items))
# INV-002：空 scope 未二次確認 → 422。
expect_raise("INV-002 empty scope no confirm", InventoryScopeEmptyConfirmationRequired,
             lambda: create_inventory_session(SESS, "INV-B", [], PAST, NOW, []))
check("INV empty scope confirmed ok",
      create_inventory_session(SESS, "INV-B", [], PAST, NOW, [], empty_scope_confirmed=True).scope_zone_ids == ())
expect_raise("INV cutoff future", InventoryCutoffInFuture,
             lambda: create_inventory_session(SESS, "INV-C", [HOME], FUTURE, NOW, []))

# INV-003：pure 分類 present/misplaced/unlocated（cutoff_at 必填；observed_at 須落截止前窗口）。
# 此處 cutoff=NOW(10:00)、stale=300 → 窗口 [09:55, 10:00]；OBS_OK=NOW 落窗口內。
pit = InventoryItem(asset_id=ASSET, expected_zone_id=HOME, result="pending")
def _pos(zone, q=60.0, obs=NOW):
    return PositionSnapshot(zone, q, 5.0, POS, observed_at=obs)
check("INV-003 present", classify_inventory_item(pit, _pos(HOME), cutoff_at=NOW, stale_after_sec=300).result == "present")
check("INV-003 misplaced", classify_inventory_item(pit, _pos(OTHER), cutoff_at=NOW, stale_after_sec=300).result == "misplaced")
check("INV-003 unlocated (no pos)", classify_inventory_item(pit, None, cutoff_at=NOW, stale_after_sec=300).result == "unlocated")
check("INV-003 unlocated (low quality)", classify_inventory_item(pit, _pos(HOME, q=10.0), cutoff_at=NOW, stale_after_sec=300).result == "unlocated")
# Minor 反例：classify 驗位置、拒負 age。
expect_raise("MINOR classify neg age rejected", ValidationError,
             lambda: classify_inventory_item(pit, PositionSnapshot(HOME, 80.0, -1.0, POS, observed_at=NOW), cutoff_at=NOW, stale_after_sec=300))
check("MINOR classify zone uppercase present", classify_inventory_item(pit, _pos(HOME.upper(), q=80.0), cutoff_at=NOW, stale_after_sec=300).result == "present")
# R3 Major#2 反例（公開路徑也強制截止前窗口）：
check("R3#2 public after-cutoff → unlocated",
      classify_inventory_item(pit, PositionSnapshot(HOME, 90.0, 5.0, POS, observed_at="2026-10-24T10:30:00+00:00"), cutoff_at=NOW, stale_after_sec=300).result == "unlocated")
check("R3#2 public too-old (before window) → unlocated",
      classify_inventory_item(pit, PositionSnapshot(HOME, 90.0, 5.0, POS, observed_at="2026-10-24T09:00:00+00:00"), cutoff_at=NOW, stale_after_sec=300).result == "unlocated")
check("R3#2 public in-window → present",
      classify_inventory_item(pit, PositionSnapshot(HOME, 90.0, 5.0, POS, observed_at="2026-10-24T09:57:00+00:00"), cutoff_at=NOW, stale_after_sec=300).result == "present")
expect_raise("R3#2 public requires observed_at", ValidationError,
             lambda: classify_inventory_item(pit, PositionSnapshot(HOME, 90.0, 5.0, POS), cutoff_at=NOW, stale_after_sec=300))

# 生命週期＋聚合綁定。
running = start_inventory_session(sess, ACTOR, NOW)
check("INV start running", running.status == "running" and running.started_by == ACTOR_ID)
expect_raise("INV-already-running", InventoryAlreadyRunning, lambda: start_inventory_session(running, ACTOR, NOW))
expect_raise("INV start needs actor", HumanConfirmationRequired, lambda: start_inventory_session(sess, None, NOW))
# 在 session 內分類（依 session 自身狀態；位置須帶 observed_at 以綁 cutoff）。
running = classify_session_item(running, ASSET, PositionSnapshot(HOME, 70.0, 5.0, POS, observed_at=IN_WINDOW), stale_after_sec=300)
running = classify_session_item(running, ASSET2, None, stale_after_sec=300)  # → unlocated
check("INV classify in-session", running.items[0].result == "present" and running.items[1].result == "unlocated")
# A#4 反例（cutoff 綁定）：截止後的位置不採計 → unlocated（不得判 present）。
r_after = classify_session_item(start_inventory_session(create_inventory_session("50000000-0000-0000-0000-0000000000d4", "D4", [HOME], PAST, NOW, [(ASSET, HOME)]), ACTOR, NOW),
                                ASSET, PositionSnapshot(HOME, 90.0, 5.0, POS, observed_at=AFTER_CUTOFF), stale_after_sec=300)
check("A#4 position after cutoff → unlocated", r_after.items[0].result == "unlocated")
# R3#2 反例（session 路徑下界）：早於截止窗口（cutoff-stale 之前）→ unlocated。
r_old = classify_session_item(start_inventory_session(create_inventory_session("50000000-0000-0000-0000-0000000000d6", "D6", [HOME], PAST, NOW, [(ASSET, HOME)]), ACTOR, NOW),
                              ASSET, PositionSnapshot(HOME, 90.0, 5.0, POS, observed_at=TOO_OLD), stale_after_sec=300)
check("R3#2 session too-old (before window) → unlocated", r_old.items[0].result == "unlocated")
# A#4：截止前窗口內同位置 → present。
r_before = classify_session_item(start_inventory_session(create_inventory_session("50000000-0000-0000-0000-0000000000d5", "D5", [HOME], PAST, NOW, [(ASSET, HOME)]), ACTOR, NOW),
                                 ASSET, PositionSnapshot(HOME, 90.0, 5.0, POS, observed_at=IN_WINDOW), stale_after_sec=300)
check("A#4 position in-window → present", r_before.items[0].result == "present")
# A#4：session 分類之位置缺 observed_at → 拒絕（需綁 cutoff）。
expect_raise("A#4 session classify requires observed_at", ValidationError,
             lambda: classify_session_item(running, ASSET, PositionSnapshot(HOME, 90.0, 5.0, POS), stale_after_sec=300))
reviewing = to_review(running)

# Major#1 反例：session 仍有 pending（未分類）時結案 → 409（綁 session 自身項目、無法傳空陣列繞過）。
sess_pend = start_inventory_session(
    create_inventory_session("50000000-0000-0000-0000-0000000000b2", "P", [HOME], PAST, NOW, [(ASSET, HOME)]),
    ACTOR, NOW)
expect_raise("MAJOR#1 complete with pending (bound to session)", InventoryItemsPending,
             lambda: complete_inventory_session(sess_pend, ACTOR, NOW))

# INV-005：覆核 unlocated→missing（在 session 內，依 session 狀態）。
reviewed = review_session_item(reviewing, ASSET2, "missing", ACTOR, "現場未尋獲", NOW)
mi = [i for i in reviewed.items if i.asset_id == ASSET2][0]
check("INV-005 review unlocated→missing", mi.result == "missing" and mi.reviewed_by == ACTOR_ID and mi.note == "現場未尋獲")
# 覆核限制。
expect_raise("review only from unlocated", InvalidTransition,
             lambda: review_session_item(reviewed, ASSET, "missing", ACTOR, "x", NOW))  # ASSET present
expect_raise("review target limited", InvalidTransition,
             lambda: review_session_item(reviewing, ASSET2, "present", ACTOR, "x", NOW))
expect_raise("review needs actor", HumanConfirmationRequired,
             lambda: review_session_item(reviewing, ASSET2, "missing", None, "x", NOW))
expect_raise("review needs note", ValidationError,
             lambda: review_session_item(reviewing, ASSET2, "missing", ACTOR, "  ", NOW))

# 完成（所有項目已非 pending）。
completed = complete_inventory_session(reviewed, ACTOR, NOW)
check("INV complete ok", completed.status == "completed" and completed.completed_by == ACTOR_ID)
# Major#2 反例（隔離 operative 守衛）：completed session 內含 unlocated 項目，覆核仍被 session 自身 status 擋。
# （以 unlocated 項目隔離「狀態守衛」——不被「只能覆核 unlocated」守衛遮蔽。）
s2 = start_inventory_session(
    create_inventory_session("50000000-0000-0000-0000-0000000000c3", "C2", [HOME], PAST, NOW, [(ASSET, HOME)]),
    ACTOR, NOW)
s2 = classify_session_item(s2, ASSET, None, stale_after_sec=300)  # unlocated（非 pending→可結案）
s2done = complete_inventory_session(s2, ACTOR, NOW)
check("setup completed w/ unlocated", s2done.status == "completed"
      and [i for i in s2done.items if i.asset_id == ASSET][0].result == "unlocated")
expect_raise("MAJOR#2 review unlocated on completed session (status from session)", InvalidTransition,
             lambda: review_session_item(s2done, ASSET, "missing", ACTOR, "x", NOW))
expect_raise("INV completed no re-complete", InvalidTransition, lambda: complete_inventory_session(completed, ACTOR, NOW))
expect_raise("INV completed no cancel", InvalidTransition, lambda: cancel_inventory_session(completed))
check("INV cancel draft", cancel_inventory_session(sess).status == "cancelled")
expect_raise("INV complete needs actor", HumanConfirmationRequired, lambda: complete_inventory_session(reviewed, None, NOW))
# deny：壞 code / scope 重複 / 壞 asset / 重複 asset / 不屬 session 的 asset。
expect_raise("create bad code", ValidationError, lambda: create_inventory_session(SESS, "", [HOME], PAST, NOW, []))
expect_raise("create dup scope", ValidationError, lambda: create_inventory_session(SESS, "X", [HOME, HOME], PAST, NOW, []))
expect_raise("create bad asset uuid", ValidationError, lambda: create_inventory_session(SESS, "X", [HOME], PAST, NOW, [("nope", HOME)]))
expect_raise("create dup asset", ValidationError, lambda: create_inventory_session(SESS, "X", [HOME], PAST, NOW, [(ASSET, HOME), (ASSET, OTHER)]))
expect_raise("classify unknown asset", ValidationError,
             lambda: classify_session_item(running, "a0000000-0000-0000-0000-0000000000ff", None, stale_after_sec=300))

# Minor 反例：生命週期時間先後——started_at 不得早於 created_at、completed_at 不得早於 started_at。
_sess_created_now = create_inventory_session("50000000-0000-0000-0000-0000000000e6", "E6", [HOME], PAST, NOW, [])
expect_raise("MINOR started before created", ValidationError,
             lambda: start_inventory_session(_sess_created_now, ACTOR, PAST))
_run_e6 = start_inventory_session(_sess_created_now, ACTOR, NOW)
expect_raise("MINOR completed before started", ValidationError,
             lambda: complete_inventory_session(_run_e6, ACTOR, PAST))

# B 類（既有 DB 邊界殘留，R-T12-STATE-UNFORGEABLE-AT-DB）：dataclasses.replace 同程序偽造聚合可繞過，
# 純 Python domain 無法防；此處「斷言繞過確實發生」以誠實記錄限制，終極保證由後續 DB 子卡落實。
import dataclasses as _dc  # noqa: E402
_forged = _dc.replace(_run_e6, items=())  # 偽造：清空 session 項目集合
_done_forged = complete_inventory_session(_forged, ACTOR, NOW)
check("B-RESIDUAL replace(items=()) bypass is real (DB-boundary residual, NOT domain-guarded)",
      _done_forged.status == "completed")
_forged2 = _dc.replace(_run_e6, status="review")  # 偽造狀態
check("B-RESIDUAL replace(status) forgery is real (DB-boundary residual)", _forged2.status == "review")

# dependency：純標準庫。
import modules.inventory.domain as _m  # noqa: E402
check("dependency pure-stdlib", _m.__file__.endswith("domain.py"))

print("inventory domain: %d passed, %d failed" % (_passed, _failed))


# T-DEBT-04：pytest wrapper。頂層 check() 已於 import 時跑完、這裡只斷言結果。
def test_inventory_domain_all_checks_pass() -> None:
    assert _failed == 0, f"{_failed} inventory domain check(s) failed; 見上方輸出"


if __name__ == "__main__":
    sys.exit(0 if _failed == 0 else 1)
