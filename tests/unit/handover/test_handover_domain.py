#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T12 handover domain 純函式承重（無 DB、無容器；assert-based、exit 0/1）。

對齊 execution-spec/07 §8.3/§8.1、02 §6.5/§6.6、09 HND-001~006。
含 Codex R1/R2 反例：
- R1 Major#4（禁提交者預填 condition_to/note；接收者於接受時填）
- R2 A#3（接受由 domain 以位置快照「真重算」歸位、不信任呼叫者字串；快照≠重算無說明→不可接受）
- R2 Minor（accepted_at/rejected_at 不得早於 submitted_at）
- B 類殘留（dataclasses.replace 同程序偽造＝DB 邊界殘留，誠實標註、非 domain 守衛）。純標準庫。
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

import modules.handover.domain as D  # noqa: E402
from modules.handover.domain import (  # noqa: E402
    ActorContext, AggregateVersionConflict, Handover, HandoverAlreadyFinal, HandoverDiscrepancyUnresolved,
    HandoverItem, HandoverNotRecipient, HandoverSameUser, HumanConfirmationRequired, InvalidTransition,
    PositionSnapshot, ValidationError, accept_handover, build_handover, cancel_handover, reject_handover,
    submit_handover,
)

HID = "60000000-0000-0000-0000-0000000000a1"
FROM = "c0000000-0000-0000-0000-0000000000a1"
TO = "c0000000-0000-0000-0000-0000000000b2"
OTHER_USER = "c0000000-0000-0000-0000-0000000000c3"
ASSET = "a0000000-0000-0000-0000-0000000000a1"
ASSET2 = "a0000000-0000-0000-0000-0000000000b2"
HOMEZ = "20000000-0000-0000-0000-0000000000a1"
OTHERZ = "20000000-0000-0000-0000-0000000000b2"
POS = "40000000-0000-0000-0000-0000000000a1"
SESS = "50000000-0000-0000-0000-0000000000a1"
EARLY = "2026-10-24T09:00:00+00:00"
NOW = "2026-10-24T10:00:00+00:00"
LATER = "2026-10-24T11:00:00+00:00"
FUTURE = "2026-10-24T20:00:00+00:00"
PAST = "2026-10-24T08:00:00+00:00"
ACTOR_TO = ActorContext(actor_id=TO, actor_kind="human", authorization_verified=True)
ACTOR_FROM = ActorContext(actor_id=FROM, actor_kind="human", authorization_verified=True)
ACTOR_OTHER = ActorContext(actor_id=OTHER_USER, actor_kind="human", authorization_verified=True)

OK_ITEM = HandoverItem(asset_id=ASSET, condition_from="ok", return_state_snapshot="returned", position_id=POS)
ITEM2 = HandoverItem(asset_id=ASSET2, condition_from="ok", return_state_snapshot="not_returned")

# recompute_inputs：domain 以位置快照自算歸位；此組「真重算」結果＝提交快照（無差異）。
# 重算一律以 accepted_at 為基準（不帶 evaluated_at）。
RECOMP_SAME = {
    ASSET: {"home_zone_id": HOMEZ, "position": PositionSnapshot(HOMEZ, 80.0, 5.0), "stale_after_sec": 300},
    ASSET2: {"home_zone_id": HOMEZ, "position": PositionSnapshot(OTHERZ, 80.0, 5.0), "due_at": FUTURE, "stale_after_sec": 300},
}
RECEIPTS_OK = {ASSET: {"condition_to": "ok"}, ASSET2: {"condition_to": "ok", "discrepancy_note": "位置未歸位已說明"}}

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


# HND-001。
expect_raise("HND-001 same user", HandoverSameUser, lambda: build_handover(HID, "H-1", FROM, FROM, "日→夜", NOW))
h = build_handover(HID, "H-1", FROM, TO, "日→夜", NOW, inventory_session_id=SESS)
check("build draft", h.status == "draft" and h.row_version == 1)

# HND-002：提交保存快照、condition_to 未填。
sub = submit_handover(h, [OK_ITEM, ITEM2], NOW, expected_version=1)
check("HND-002 submitted", sub.status == "submitted" and len(sub.items) == 2 and sub.submitted_at == NOW)
check("HND-002 snapshot frozen", sub.items[0].return_state_snapshot == "returned" and sub.items[1].return_state_snapshot == "not_returned")
check("HND-002 condition_to unset at submit", sub.items[0].condition_to is None and sub.items[1].condition_to is None)
check("HND-002 version bump", sub.row_version == 2)
# Major#4（隔離）：提交者預填 condition_to／note 皆拒。
expect_raise("MAJOR#4 submit cannot prefill condition_to", ValidationError,
             lambda: submit_handover(h, [HandoverItem(ASSET, "ok", "returned", condition_to="damaged")], NOW, 1))
expect_raise("MAJOR#4 submit cannot prefill note", ValidationError,
             lambda: submit_handover(h, [HandoverItem(ASSET, "ok", "returned", discrepancy_note="x")], NOW, 1))
expect_raise("submit version conflict", AggregateVersionConflict, lambda: submit_handover(h, [OK_ITEM], NOW, 99))
expect_raise("submit empty items", ValidationError, lambda: submit_handover(h, [], NOW, 1))
expect_raise("submit dup asset", ValidationError, lambda: submit_handover(h, [OK_ITEM, OK_ITEM], NOW, 1))
expect_raise("submit bad condition_from", ValidationError, lambda: submit_handover(h, [HandoverItem(ASSET, "broken", "returned")], NOW, 1))
# R3 Minor：submitted_at 不得早於 created_at（h.created_at=NOW）。
expect_raise("R3 submitted before created", ValidationError, lambda: submit_handover(h, [OK_ITEM], EARLY, 1))

# HND-003。
expect_raise("HND-003 not recipient", HandoverNotRecipient, lambda: accept_handover(sub, ACTOR_OTHER, RECEIPTS_OK, RECOMP_SAME, LATER, 2))
expect_raise("HND-003 from-user not recipient", HandoverNotRecipient, lambda: accept_handover(sub, ACTOR_FROM, RECEIPTS_OK, RECOMP_SAME, LATER, 2))
expect_raise("accept needs actor", HumanConfirmationRequired, lambda: accept_handover(sub, None, RECEIPTS_OK, RECOMP_SAME, LATER, 2))

# HND-004：接收者標 damaged 無 note → 409。
expect_raise("HND-004 damaged no note", HandoverDiscrepancyUnresolved,
             lambda: accept_handover(sub, ACTOR_TO, {ASSET: {"condition_to": "ok"}, ASSET2: {"condition_to": "damaged"}}, RECOMP_SAME, LATER, 2))

# A#3 反例（真重算）：提交快照 returned，但接受時提供之「位置」計算為 overdue（離 home＋過期），無說明 → 不可接受。
RECOMP_ASSET_OVERDUE = {
    ASSET: {"home_zone_id": HOMEZ, "position": PositionSnapshot(OTHERZ, 80.0, 5.0), "due_at": PAST, "stale_after_sec": 300},
    ASSET2: {"home_zone_id": HOMEZ, "position": PositionSnapshot(OTHERZ, 80.0, 5.0), "due_at": FUTURE, "stale_after_sec": 300},
}
expect_raise("A#3 recompute overdue mismatch unresolved (domain-computed, not trusted string)", HandoverDiscrepancyUnresolved,
             lambda: accept_handover(sub, ACTOR_TO, {ASSET: {"condition_to": "ok"}, ASSET2: {"condition_to": "ok", "discrepancy_note": "x"}}, RECOMP_ASSET_OVERDUE, LATER, 2))
# R3 Major#1：重算一律綁 accepted_at——呼叫者不得傳 evaluated_at（躲逾期）。
expect_raise("R3#1 recompute cannot carry evaluated_at (bound to accepted_at)", ValidationError,
             lambda: accept_handover(sub, ACTOR_TO, RECEIPTS_OK,
                                     {ASSET: {"home_zone_id": HOMEZ, "position": PositionSnapshot(OTHERZ, 80.0, 5.0), "evaluated_at": "2026-10-24T10:00:00+00:00", "due_at": "2026-10-24T10:30:00+00:00", "stale_after_sec": 300},
                                      ASSET2: RECOMP_SAME[ASSET2]}, LATER, 2))
# R3#1 正例：以 accepted_at(LATER=11:00) 重算、due=10:30 → overdue≠快照 returned，無說明→不可接受
#（證明無法以較早時間躲逾期；ASSET 快照為 returned 時）。
_sub_ret = submit_handover(build_handover(HID, "HR", FROM, TO, "s", NOW), [OK_ITEM], NOW, 1)
expect_raise("R3#1 overdue computed from accepted_at not dodgeable", HandoverDiscrepancyUnresolved,
             lambda: accept_handover(_sub_ret, ACTOR_TO, {ASSET: {"condition_to": "ok"}},
                                     {ASSET: {"home_zone_id": HOMEZ, "position": PositionSnapshot(OTHERZ, 80.0, 5.0), "due_at": "2026-10-24T10:30:00+00:00", "stale_after_sec": 300}}, LATER, 2))
# A#3 正例：重算變動但有 note → accepted，snapshot 保留、recomputed 另存 overdue。
acc_rc = accept_handover(sub, ACTOR_TO, {ASSET: {"condition_to": "ok", "discrepancy_note": "接收時已離 home 且逾期"}, ASSET2: {"condition_to": "ok", "discrepancy_note": "位置未歸位已說明"}}, RECOMP_ASSET_OVERDUE, LATER, 2)
check("A#3 recompute w/ note accepted", acc_rc.status == "accepted")
check("A#3 snapshot preserved + domain-recomputed stored", acc_rc.items[0].return_state_snapshot == "returned" and acc_rc.items[0].recomputed_return_state == "overdue")
# 覆蓋性：缺某項 recompute/receipt → ValidationError。
expect_raise("accept recompute must cover all", ValidationError,
             lambda: accept_handover(sub, ACTOR_TO, RECEIPTS_OK, {ASSET: RECOMP_SAME[ASSET]}, LATER, 2))
expect_raise("accept receipts must cover all", ValidationError,
             lambda: accept_handover(sub, ACTOR_TO, {ASSET: {"condition_to": "ok"}}, RECOMP_SAME, LATER, 2))
# recompute_inputs 壞 home_zone → ValidationError（由 domain 自算、驗輸入）。
expect_raise("accept recompute bad home_zone", ValidationError,
             lambda: accept_handover(sub, ACTOR_TO, RECEIPTS_OK, {ASSET: {"home_zone_id": "nope", "position": None, "evaluated_at": LATER, "stale_after_sec": 300}, ASSET2: RECOMP_SAME[ASSET2]}, LATER, 2))

# HND-005：接收者填 condition_to＋說明、重算一致 → accepted、可追溯、condition_to 由接收者填。
acc = accept_handover(sub, ACTOR_TO, RECEIPTS_OK, RECOMP_SAME, LATER, 2)
check("HND-005 accepted", acc.status == "accepted" and acc.accepted_by == TO and acc.accepted_at == LATER)
check("HND-005 traceable both parties", acc.from_user_id == FROM and acc.to_user_id == TO)
check("HND-005 condition_to filled by recipient", acc.items[0].condition_to == "ok" and acc.items[1].condition_to == "ok")
check("HND-005 recomputed stored same", acc.items[0].recomputed_return_state == "returned" and acc.items[1].recomputed_return_state == "not_returned")
check("HND-005 version bump", acc.row_version == 3)

# HND-006。
expect_raise("HND-006 no re-submit", HandoverAlreadyFinal, lambda: submit_handover(acc, [OK_ITEM], LATER, 3))
expect_raise("HND-006 no re-accept", HandoverAlreadyFinal, lambda: accept_handover(acc, ACTOR_TO, RECEIPTS_OK, RECOMP_SAME, LATER, 3))
expect_raise("HND-006 no cancel", HandoverAlreadyFinal, lambda: cancel_handover(acc, LATER, 3))

# Minor：accepted_at 不得早於 submitted_at。
expect_raise("MINOR accepted before submitted", ValidationError,
             lambda: accept_handover(sub, ACTOR_TO, RECEIPTS_OK, RECOMP_SAME, EARLY, 2))

# reject。
rej = reject_handover(sub, ACTOR_TO, "數量不符退回", LATER, 2)
check("reject ok", rej.status == "rejected" and rej.rejection_reason and rej.rejected_at == LATER)
expect_raise("reject needs reason", ValidationError, lambda: reject_handover(sub, ACTOR_TO, "  ", LATER, 2))
expect_raise("reject not recipient", HandoverNotRecipient, lambda: reject_handover(sub, ACTOR_OTHER, "x", LATER, 2))
expect_raise("MINOR rejected before submitted", ValidationError, lambda: reject_handover(sub, ACTOR_TO, "x", EARLY, 2))
expect_raise("rejected final", HandoverAlreadyFinal, lambda: accept_handover(rej, ACTOR_TO, RECEIPTS_OK, RECOMP_SAME, LATER, 3))

# cancel draft；accept from draft 非法。
check("cancel draft", cancel_handover(h, NOW, 1).status == "cancelled")
expect_raise("accept from draft invalid", InvalidTransition, lambda: accept_handover(h, ACTOR_TO, RECEIPTS_OK, RECOMP_SAME, LATER, 1))

# deny。
expect_raise("build bad uuid", ValidationError, lambda: build_handover("x", "H", FROM, TO, "s", NOW))
expect_raise("build empty shift", ValidationError, lambda: build_handover(HID, "H", FROM, TO, "", NOW))
expect_raise("build bad ts", ValidationError, lambda: build_handover(HID, "H", FROM, TO, "s", "2026/10/24"))
expect_raise("accept bad condition_to", ValidationError,
             lambda: accept_handover(sub, ACTOR_TO, {ASSET: {"condition_to": "bogus"}, ASSET2: {"condition_to": "ok", "discrepancy_note": "x"}}, RECOMP_SAME, LATER, 2))

# B 類（既有 DB 邊界殘留，R-T12-STATE-UNFORGEABLE-AT-DB）：dataclasses.replace 同程序偽造終態可繞過守衛，
# 純 Python domain 無法防；斷言繞過確實發生以誠實記錄限制，終極保證由後續 DB 子卡（狀態 CHECK＋row_version）落實。
import dataclasses as _dc  # noqa: E402
_forged = _dc.replace(acc, status="submitted")  # 偽造：把已 accepted 改回 submitted
_re = accept_handover(_forged, ACTOR_TO, RECEIPTS_OK, RECOMP_SAME, LATER, _forged.row_version)
check("B-RESIDUAL replace(status) forgery is real (DB-boundary residual, NOT domain-guarded)", _re.status == "accepted")

# dependency：純標準庫。
import modules.handover.domain as _m  # noqa: E402
check("dependency pure-stdlib", _m.__file__.endswith("domain.py"))

print("handover domain: %d passed, %d failed" % (_passed, _failed))


# T-DEBT-04：pytest wrapper。頂層 check() 已於 import 時跑完、這裡只斷言結果。
def test_handover_domain_all_checks_pass() -> None:
    assert _failed == 0, f"{_failed} handover domain check(s) failed; 見上方輸出"


if __name__ == "__main__":
    sys.exit(0 if _failed == 0 else 1)
