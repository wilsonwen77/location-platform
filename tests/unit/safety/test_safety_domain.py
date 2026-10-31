#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T09a 安全事件 domain 純函式承重（無 DB、無容器；assert-based、exit 0/1）。

對齊 construction-blueprint/04：確定性（event_id 必填、無隨機）、證據不足不硬判（跌倒三段/靜止多條件/§8.3 矛盾降級）、
狀態機完整 5×5 轉移矩陣、逐閘人工確認閘需已驗證授權情境 ActorContext、樂觀鎖、
resolved 需結案碼+說明、cancelled 需來源+理由且不可刪、觸發來源 auto_fall↔auto_rule 映射、
狀態旁路封印（直接建構 / dataclasses.replace 皆擋）。純標準庫。
"""
import dataclasses
import operator
import sys
from pathlib import Path

for _s in ("stdout", "stderr"):
    try:
        getattr(sys, _s).reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

PLATFORM_ROOT = Path(__file__).resolve().parents[3]  # tests/unit/safety → platform
sys.path.insert(0, str(PLATFORM_ROOT))

import modules.safety.domain as D  # noqa: E402
from modules.safety.domain import (  # noqa: E402
    ActorContext, AggregateVersionConflict, EvidenceInsufficient, HumanConfirmationRequired,
    InvalidTransition, SafetyEvent, StateBypassError, ValidationError, apply_transition, build_event,
    trigger_source_from_api, trigger_source_to_api,
)

DEV = "d0000000-0000-0000-0000-0000000000a1"
ASSET = "a0000000-0000-0000-0000-0000000000a1"
ACTOR_ID = "c0000000-0000-0000-0000-0000000000a1"
EVID = "e0000000-0000-0000-0000-0000000000a1"
AT = "2026-10-24T10:00:00+00:00"

ACTOR = ActorContext(actor_id=ACTOR_ID, actor_kind="human", authorization_verified=True)
ACTOR_INTEG = ActorContext(actor_id=ACTOR_ID, actor_kind="approved_integration", authorization_verified=True)

FALL_STAGES = ("impact_candidate", "posture_or_motion_change", "post_impact_stillness")
IMMOBILITY_COND = ("device_online", "carrier_bound", "motion_quality_ok",
                   "position_no_separation", "scenario_allowed")
STATES = ("open", "acknowledged", "in_progress", "resolved", "cancelled")
ALLOWED = {
    "open": ("acknowledged", "cancelled"),
    "acknowledged": ("in_progress", "cancelled"),
    "in_progress": ("resolved", "cancelled"),
    "resolved": (),
    "cancelled": (),
}

results = []


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (" :: " + detail) if detail else ""), flush=True)


def expect_raises(name, exc, fn):
    try:
        fn()
        record(name, False, "未拋出 %s" % exc.__name__)
    except exc:
        record(name, True)
    except Exception as e:  # noqa: BLE001
        record(name, False, "拋出 %s 非 %s" % (type(e).__name__, exc.__name__))


def ev(types, role="supporting"):
    return [{"role": role, "evidence_id": EVID, "evidence_type": t} for t in types]


def mk(event_type, trigger="app_button", dedupe="k", eid=EVID, **kw):
    return build_event(event_type, trigger, DEV, dedupe, AT, "rv1", eid, **kw)


def attempt(e, to):
    """供轉移矩陣：備齊 actor+resolution+cancel，使成敗只由轉移合法性決定。"""
    return apply_transition(e, to, e.aggregate_version, actor=ACTOR,
                            resolution_code="handled", resolution_note="n",
                            cancel_source="s", cancel_reason="r")


def main():
    # ── build：SOS open（API app_button）──
    sos = mk("sos", "app_button", "sos|%s" % DEV)
    record("build SOS → status=open/severity=critical/version=1",
           sos.status == "open" and sos.severity == "critical" and sos.aggregate_version == 1, "sev=%s" % sos.severity)
    record("build SOS → is_open True", sos.is_open() is True)

    # ── §1 確定性＋event_id 必填（無隨機）──
    expect_raises("deny event_id 缺（None）→ ValidationError", ValidationError,
                  lambda: build_event("sos", "app_button", DEV, "k", AT, "rv1", None))
    expect_raises("deny event_id 完全省略 → ValidationError（非 TypeError）", ValidationError,
                  lambda: build_event("sos", "app_button", DEV, "k", AT, "rv1"))
    expect_raises("deny event_id 非 UUID → ValidationError", ValidationError,
                  lambda: build_event("sos", "app_button", DEV, "k", AT, "rv1", "not-a-uuid"))
    d1 = mk("tamper_suspected", "auto_fall", "t|k")
    d2 = mk("tamper_suspected", "auto_fall", "t|k")
    record("確定性：相同輸入（含 event_id）→ 完全相同事件", d1 == d2 and isinstance(d1, SafetyEvent))

    # ── §9.1 觸發來源映射：API auto_fall → 持久化 auto_rule ──
    auto = mk("sos", "auto_fall", "sos|auto|%s" % DEV)
    record("build SOS(auto_fall) → 持久化 trigger_source=auto_rule", auto.trigger_source == "auto_rule",
           "stored=%s" % auto.trigger_source)
    record("map from_api auto_fall→auto_rule", trigger_source_from_api("auto_fall") == "auto_rule")
    record("map to_api auto_rule→auto_fall", trigger_source_to_api("auto_rule") == "auto_fall")
    record("map 其餘來源 identity", trigger_source_from_api("app_button") == "app_button"
           and trigger_source_to_api("caregiver") == "caregiver")
    record("map 雙向回原", trigger_source_to_api(trigger_source_from_api("auto_fall")) == "auto_fall")
    expect_raises("deny API 邊界收 auto_rule（持久化值）→ ValidationError", ValidationError,
                  lambda: mk("sos", "auto_rule", "k"))
    expect_raises("deny from_api 未知值 → ValidationError", ValidationError,
                  lambda: trigger_source_from_api("telepathy"))

    # ── §8.1 跌倒三段 ──
    expect_raises("deny fall 無證據 → EvidenceInsufficient", EvidenceInsufficient,
                  lambda: mk("fall_suspected", "auto_fall", "fall|%s" % DEV))
    expect_raises("deny fall 僅一段（缺兩段）→ EvidenceInsufficient", EvidenceInsufficient,
                  lambda: mk("fall_suspected", "auto_fall", "k", evidence=ev(("impact_candidate",))))
    fall = mk("fall_suspected", "auto_fall", "fall|%s" % DEV, evidence=ev(FALL_STAGES))
    record("allow fall 三段齊 → open/high/持久化 auto_rule",
           fall.status == "open" and fall.severity == "high" and fall.trigger_source == "auto_rule")
    # 深層不可變：evidence 內層驗證後不可竄改（MappingProxyType）。
    expect_raises("evidence 內層竄改（下標指派）→ TypeError（深凍）", TypeError,
                  lambda: operator.setitem(fall.evidence[0], "role", "contradicting"))

    # ── §8.3 降級：三段/條件齊但有任何 contradicting 證據 → not_evaluable ──
    expect_raises("§8.3 fall 三段齊但有 contradicting(untrusted_time) → EvidenceInsufficient", EvidenceInsufficient,
                  lambda: mk("fall_suspected", "auto_fall", "k",
                             evidence=ev(FALL_STAGES) + ev(("untrusted_time",), role="contradicting")))

    # ── §7 immobility 多條件 ＋ §8.3 ──
    expect_raises("deny immobility 缺一條件 → EvidenceInsufficient", EvidenceInsufficient,
                  lambda: mk("immobility_suspected", "auto_fall", "k", evidence=ev(IMMOBILITY_COND[:-1])))
    expect_raises("§8.3 immobility 條件齊但有 contradicting(not_worn) → EvidenceInsufficient", EvidenceInsufficient,
                  lambda: mk("immobility_suspected", "auto_fall", "k",
                             evidence=ev(IMMOBILITY_COND) + ev(("not_worn",), role="contradicting")))
    immo = mk("immobility_suspected", "auto_fall", "im|%s" % DEV, evidence=ev(IMMOBILITY_COND))
    record("allow immobility 條件齊 → open/high", immo.status == "open" and immo.severity == "high")

    # ── build 驗證 deny ──
    expect_raises("deny event_type 非法 → ValidationError", ValidationError,
                  lambda: mk("boom", "app_button", "k"))
    expect_raises("deny trigger_source 非法 → ValidationError", ValidationError,
                  lambda: mk("sos", "telepathy", "k"))
    expect_raises("deny device_id 非 UUID → ValidationError", ValidationError,
                  lambda: build_event("sos", "app_button", "not-uuid", "k", AT, "rv1", EVID))
    expect_raises("deny detected_at 非 tz → ValidationError", ValidationError,
                  lambda: build_event("sos", "app_button", DEV, "k", "2026-10-24 10:00", "rv1", EVID))
    expect_raises("deny dedupe_key 空 → ValidationError", ValidationError,
                  lambda: mk("sos", "app_button", ""))
    expect_raises("deny engineering_score 超界 → ValidationError", ValidationError,
                  lambda: mk("sos", "app_button", "k", engineering_score=101))
    expect_raises("deny evidence.role 非法 → ValidationError", ValidationError,
                  lambda: mk("fall_suspected", "auto_fall", "k", evidence=[{"role": "hearsay", "evidence_id": EVID}]))
    expect_raises("deny evidence.evidence_type 空白 → ValidationError", ValidationError,
                  lambda: mk("sos", "app_button", "k",
                             evidence=[{"role": "supporting", "evidence_id": EVID, "evidence_type": "  "}]))

    # ── 代表性事件（各狀態）──
    e_open = mk("sos", "app_button", "m|%s" % DEV)
    e_ack = apply_transition(e_open, "acknowledged", 1, actor=ACTOR)
    e_prog = apply_transition(e_ack, "in_progress", 2, actor=ACTOR)
    e_res = apply_transition(e_prog, "resolved", 3, actor=ACTOR, resolution_code="handled", resolution_note="真人到場")
    e_canc = apply_transition(e_open, "cancelled", 1, actor=ACTOR, cancel_source="caregiver", cancel_reason="誤觸")
    STATE_EVENT = {"open": e_open, "acknowledged": e_ack, "in_progress": e_prog, "resolved": e_res, "cancelled": e_canc}
    record("allow open→acknowledged(已驗證真人) → ack_by 設、version=2",
           e_ack.acknowledged_by == ACTOR_ID and e_ack.aggregate_version == 2)
    record("allow 核准整合方亦可 ack",
           apply_transition(e_open, "acknowledged", 1, actor=ACTOR_INTEG).status == "acknowledged")
    record("allow in_progress→resolved(碼+說明) → version=4",
           e_res.status == "resolved" and e_res.resolution_code == "handled" and e_res.aggregate_version == 4)
    record("cancelled 原事件欄位保留（不可刪）",
           e_canc.status == "cancelled" and e_canc.cancel_reason == "誤觸" and e_canc.event_type == "sos"
           and e_canc.id == e_open.id)

    # ── 完整 5×5 轉移矩陣（allow / deny 全覆蓋，含自轉、回退、終態再轉）──
    for frm in STATES:
        e = STATE_EVENT[frm]
        for to in STATES:
            if to in ALLOWED[frm]:
                res = attempt(e, to)
                record("matrix allow %s→%s" % (frm, to), res.status == to and res.aggregate_version == e.aggregate_version + 1)
            else:
                expect_raises("matrix deny %s→%s" % (frm, to), InvalidTransition,
                              lambda e=e, to=to: attempt(e, to))

    # ── 樂觀鎖 ──
    expect_raises("deny 版本不符 → AggregateVersionConflict", AggregateVersionConflict,
                  lambda: apply_transition(e_ack, "in_progress", 1, actor=ACTOR))

    # ── 逐閘人工確認閘：每個 actor-required 轉移缺 actor → HumanConfirmationRequired ──
    expect_raises("gate open→acknowledged 無 actor", HumanConfirmationRequired,
                  lambda: apply_transition(e_open, "acknowledged", 1))
    expect_raises("gate open→cancelled 無 actor", HumanConfirmationRequired,
                  lambda: apply_transition(e_open, "cancelled", 1, cancel_source="s", cancel_reason="r"))
    expect_raises("gate acknowledged→in_progress 無 actor", HumanConfirmationRequired,
                  lambda: apply_transition(e_ack, "in_progress", 2))
    expect_raises("deny acknowledged→resolved 跳步", InvalidTransition,
                  lambda: apply_transition(e_ack, "resolved", 2, actor=ACTOR,
                                           resolution_code="h", resolution_note="n"))
    expect_raises("gate acknowledged→cancelled 無 actor", HumanConfirmationRequired,
                  lambda: apply_transition(e_ack, "cancelled", 2, cancel_source="s", cancel_reason="r"))
    expect_raises("gate in_progress→resolved 無 actor", HumanConfirmationRequired,
                  lambda: apply_transition(e_prog, "resolved", 3, resolution_code="h", resolution_note="n"))
    expect_raises("gate in_progress→cancelled 無 actor", HumanConfirmationRequired,
                  lambda: apply_transition(e_prog, "cancelled", 3, cancel_source="s", cancel_reason="r"))
    # actor 情境變體
    expect_raises("gate 裸 UUID 字串非授權情境", HumanConfirmationRequired,
                  lambda: apply_transition(e_open, "acknowledged", 1, actor=ACTOR_ID))
    expect_raises("gate 未驗證授權情境", HumanConfirmationRequired,
                  lambda: apply_transition(e_open, "acknowledged", 1, actor=ActorContext(ACTOR_ID, "human", False)))
    expect_raises("gate actor_kind 非法", HumanConfirmationRequired,
                  lambda: apply_transition(e_open, "acknowledged", 1, actor=ActorContext(ACTOR_ID, "robot", True)))
    expect_raises("gate actor_id 非 UUID", HumanConfirmationRequired,
                  lambda: apply_transition(e_open, "acknowledged", 1, actor=ActorContext("not-uuid", "human", True)))

    # ── resolved/cancelled 必填 + m1 空白 ──
    expect_raises("deny resolved 缺結案碼/說明 → ValidationError", ValidationError,
                  lambda: apply_transition(e_prog, "resolved", 3, actor=ACTOR))
    expect_raises("deny resolved 結案碼純空白（m1）→ ValidationError", ValidationError,
                  lambda: apply_transition(e_prog, "resolved", 3, actor=ACTOR, resolution_code="   ", resolution_note="n"))
    expect_raises("deny resolved 說明純空白 → ValidationError", ValidationError,
                  lambda: apply_transition(e_prog, "resolved", 3, actor=ACTOR, resolution_code="h", resolution_note="   "))
    expect_raises("deny cancelled 缺來源/理由 → ValidationError", ValidationError,
                  lambda: apply_transition(e_open, "cancelled", 1, actor=ACTOR))

    # ── M1 狀態旁路封印：直接建構 / dataclasses.replace 皆擋；公開名不外露 ──
    expect_raises("M1 直接建構 SafetyEvent → StateBypassError", StateBypassError,
                  lambda: SafetyEvent(id=EVID, device_id=DEV, event_type="sos", trigger_source="auto_rule",
                                      severity="critical", status="resolved", dedupe_key="k", first_detected_at=AT,
                                      last_detected_at=AT, rule_version="rv1", aggregate_version=999))
    expect_raises("M1 dataclasses.replace 竄改狀態 → StateBypassError", StateBypassError,
                  lambda: dataclasses.replace(e_open, status="resolved", aggregate_version=999))
    record("M1 公開 helper 名不外露：無 D.replace_event", not hasattr(D, "replace_event"))
    record("M1 私有 _replace_event 仍存在（僅內部用）", hasattr(D, "_replace_event"))

    # ── PLATFORM-EVENT-SUBJECT-REF：聯盟接通對象欄（subject_ref=asset_id、external_ref、floor_id、zone_id）──
    FLOOR = "41000000-0000-0000-0000-0000000000a1"
    ZONE = "21000000-0000-0000-0000-0000000000a1"
    # allow：合法新欄齊備 → 落於 event；subject_ref 語意＝asset_id（domain 不另設欄）。
    srf = mk("sos", "app_button", "subj|%s" % DEV, asset_id=ASSET, floor_id=FLOOR, zone_id=ZONE,
             external_ref="org-opaque-001")
    record("subject-ref allow：build 帶 asset/floor/zone/external_ref → 落於事件",
           srf.asset_id == ASSET and srf.floor_id == FLOOR and srf.zone_id == ZONE
           and srf.external_ref == "org-opaque-001")
    # 省略新欄 → 皆 None（向後相容；dependency 面的 domain 對應）。
    bare = mk("sos", "app_button", "subj|bare|%s" % DEV)
    record("subject-ref dependency：省略新欄 → external_ref/floor_id/zone_id 皆 None",
           bare.external_ref is None and bare.floor_id is None and bare.zone_id is None)
    # deny：floor/zone 非 UUID、zone 無 floor、external_ref 長度界（故意違規）。
    expect_raises("deny floor_id 非 UUID → ValidationError", ValidationError,
                  lambda: mk("sos", "app_button", "k", floor_id="not-a-uuid"))
    expect_raises("deny zone_id 非 UUID → ValidationError", ValidationError,
                  lambda: mk("sos", "app_button", "k", floor_id=FLOOR, zone_id="not-a-uuid"))
    expect_raises("deny zone 無 floor（zone-needs-floor）→ ValidationError", ValidationError,
                  lambda: mk("sos", "app_button", "k", zone_id=ZONE))
    expect_raises("deny external_ref 超過 128 → ValidationError", ValidationError,
                  lambda: mk("sos", "app_button", "k", external_ref="x" * 129))
    expect_raises("deny external_ref 空字串（1..128）→ ValidationError", ValidationError,
                  lambda: mk("sos", "app_button", "k", external_ref=""))
    # view：api.safety_event_view 曝露新欄；缺欄回 None（契約 nullable、相容面）。
    from modules.safety.api import safety_event_view  # noqa: E402
    full_row = {"id": EVID, "event_type": "sos", "trigger_source": "app_button", "severity": "critical",
                "status": "open", "first_detected_at": AT, "server_received_at": AT, "aggregate_version": 1,
                "subject_ref": ASSET, "external_ref": "org-opaque-001", "floor_id": FLOOR, "zone_id": ZONE}
    v = safety_event_view(full_row)
    record("view 曝露 subject_ref/external_ref/floor_id/zone_id",
           v.get("subject_ref") == ASSET and v.get("external_ref") == "org-opaque-001"
           and v.get("floor_id") == FLOOR and v.get("zone_id") == ZONE)
    v_bare = safety_event_view({"id": EVID, "event_type": "sos", "trigger_source": "app_button",
                                "severity": "critical", "status": "open", "first_detected_at": AT,
                                "server_received_at": AT, "aggregate_version": 1})
    record("view 缺新欄 → 回 None（契約 nullable、舊消費端相容）",
           v_bare.get("subject_ref") is None and v_bare.get("external_ref") is None
           and v_bare.get("floor_id") is None and v_bare.get("zone_id") is None)

    # ── 映射鏈回歸（Codex Major#3）：adapter _row_to_event 位置映射 r[11..14] 固定回歸 ──
    from modules.safety.adapters.sql import _row_to_event  # noqa: E402
    # _VIEW_COLS 順序：id,event_type,trigger_source,severity,status,first_detected_at,server_received_at,
    #   aggregate_version,engineering_score,acknowledged_at,evidence_summary,asset_id,external_ref,floor_id,zone_id
    row = (EVID, "sos", "app_button", "critical", "open", None, None, 1, None, None, {},
           ASSET, "org-opaque-001", FLOOR, ZONE)
    mapped = _row_to_event(row)
    record("adapter _row_to_event：r[11..14] → subject_ref/external_ref/floor_id/zone_id 正確映射",
           mapped["subject_ref"] == ASSET and mapped["external_ref"] == "org-opaque-001"
           and mapped["floor_id"] == FLOOR and mapped["zone_id"] == ZONE)
    row_null = (EVID, "sos", "app_button", "critical", "open", None, None, 1, None, None, {},
                None, None, None, None)
    mapped_null = _row_to_event(row_null)
    record("adapter _row_to_event：新欄 NULL → None（相容）",
           mapped_null["subject_ref"] is None and mapped_null["external_ref"] is None
           and mapped_null["floor_id"] is None and mapped_null["zone_id"] is None)

    # ── 生產鏈回歸（Codex Major#3）：create_sos_event → allowlist → build_event → store.insert_open_event ──
    from modules.safety.application import create_sos_event  # noqa: E402
    CLIENT = "b0000000-0000-0000-0000-0000000000a1"

    class _FakeStore:
        """最小假 store：捕捉傳入 insert_open_event 的事件，驗新欄是否穿過生產鏈。"""
        def __init__(self):
            self.captured = None
        def device_in_scope(self, d):
            return True
        def asset_in_scope(self, a):
            return True
        def floor_in_scope(self, f):
            return True
        def zone_in_scope(self, z):
            return True
        def sos_trigger_authorized(self, p, d, t):
            return True
        def find_open_by_dedupe(self, et, dk):
            return None
        def insert_open_event(self, event, *, evidence_summary=None):
            self.captured = event
            return {"server_received_at": AT, "aggregate_version": 1}

    store = _FakeStore()
    body = {"client_event_id": CLIENT, "device_id": DEV, "trigger_source": "app_button",
            "triggered_at": AT, "payload_hash": "a" * 64, "asset_id": ASSET,
            "external_ref": "org-opaque-001", "floor_id": FLOOR, "zone_id": ZONE}
    create_sos_event(store, body, principal_id=ACTOR_ID)
    record("create_sos_event：新欄經 allowlist→build→insert 穿過生產鏈",
           store.captured is not None and store.captured.asset_id == ASSET
           and store.captured.external_ref == "org-opaque-001"
           and store.captured.floor_id == FLOOR and store.captured.zone_id == ZONE)
    expect_raises("create_sos_event：未知欄位（allowlist 外）→ ValidationError", ValidationError,
                  lambda: create_sos_event(_FakeStore(),
                      {"client_event_id": CLIENT, "device_id": DEV, "trigger_source": "app_button",
                       "triggered_at": AT, "payload_hash": "a" * 64, "bogus": 1}, principal_id=ACTOR_ID))

    ok = all(r[1] for r in results)
    print("\n==== 總結 %d/%d PASS ====" % (sum(1 for x in results if x[1]), len(results)), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
