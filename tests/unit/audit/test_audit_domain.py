#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T13 稽核/發件匣 domain 純函式承重（無 DB、無容器；assert-based、exit 0/1）。

對齊 migration 0006 與凍結契約 envelope.schema.json。R3 收 Codex R2 六 Major＋二 Minor（根治）：
- 錨點強制（M#1）：verify_chain 必帶 expected_count/expected_tail_hash，缺則 ANCHOR_REQUIRED；刪尾/整段重算以錨點偵測。
- 遮罩 camelCase（M#2）：sourceIp/sourceIP/paymentCvv/userSsn 不外洩；forwarded_message 不誤遮。
- JSON 安全（M#3）：NaN/Infinity 拒絕。
- envelope 契約（M#4）：UUID fullmatch 拒尾換行；occurred_at 真 RFC3339 日期（拒 2026-99-99）。
純標準庫。涵蓋 allow/deny/dependency/mutation。
"""
import operator
import sys
from collections.abc import Mapping
from pathlib import Path

for _s in ("stdout", "stderr"):
    try:
        getattr(sys, _s).reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

PLATFORM_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PLATFORM_ROOT))

import modules.audit.domain as D  # noqa: E402
from modules.audit.domain import (  # noqa: E402
    ACTOR_KINDS,
    AuditChainBroken,
    AuditValidationError,
    OutboxValidationError,
    build_audit_entry,
    build_envelope,
    compute_chain_commitment,
    mask_detail,
    verify_chain,
)

results = []


def record(name, ok):
    results.append((name, bool(ok)))


def expect_raises(name, exc, fn):
    try:
        fn()
    except exc:
        record(name, True)
    except Exception as e:  # noqa: BLE001
        record(name + " [wrong-exc:%s]" % type(e).__name__, False)
    else:
        record(name + " [no-raise]", False)


def expect_chain_code(name, code, fn):
    """斷言 AuditChainBroken 且 .code 等於指定碼（讓錨點守衛可被 mutation 獨立偵測）。"""
    try:
        fn()
    except AuditChainBroken as e:
        record(name + " [code=%s]" % e.code, e.code == code)
    except Exception as e:  # noqa: BLE001
        record(name + " [wrong-exc:%s]" % type(e).__name__, False)
    else:
        record(name + " [no-raise]", False)


INST = "11111111-1111-4111-8111-111111111111"
TEN = "22222222-2222-4222-8222-222222222222"
ACTOR = "33333333-3333-4333-8333-333333333333"
AGG = "44444444-4444-4444-8444-444444444444"
EVID = "018f6e4a-1c7a-7abc-8def-0123456789ab"  # UUIDv7
AT = "2026-10-24T09:00:00Z"


def _entry(prev, action="read", resource_id="r1", detail=None, occurred_at=AT):
    return build_audit_entry(
        prev_hash=prev, installation_id=INST, tenant_id=TEN, actor_id=ACTOR,
        actor_kind="principal", action=action, resource_type="asset",
        resource_id=resource_id, occurred_at=occurred_at, detail=detail or {},
    )


def main():
    import dataclasses as _dc

    e1 = _entry(None, action="read")
    e2 = _entry(e1.entry_hash, action="update")
    e3 = _entry(e2.entry_hash, action="delete")
    CNT, TAIL = 3, e3.entry_hash

    def vc(entries, count=CNT, tail=TAIL, **kw):
        return verify_chain(entries, expected_count=count, expected_tail_hash=tail, **kw)

    # ── ALLOW ───────────────────────────────────────────────────
    record("entry_hash 64 hex", len(e1.entry_hash) == 64 and all(c in "0123456789abcdef" for c in e1.entry_hash))
    record("genesis prev_hash=None", e1.prev_hash is None)
    record("鏈結 e2.prev=e1.hash、e3.prev=e2.hash", e2.prev_hash == e1.entry_hash and e3.prev_hash == e2.entry_hash)
    try:
        vc([e1, e2, e3]); record("合法鏈＋相符錨點通過", True)
    except Exception:  # noqa: BLE001
        record("合法鏈＋相符錨點通過", False)
    record("確定性 相同輸入→相同 hash", _entry(None, action="read").entry_hash == e1.entry_hash)
    record("不同 action→不同 hash", _entry(None, action="write").entry_hash != e1.entry_hash)
    c = compute_chain_commitment([e1, e2, e3])
    record("commitment count/head/tail 正確", c["count"] == 3 and c["head_prev_hash"] is None and c["tail_hash"] == TAIL)
    try:
        vc([], count=0, tail=None); record("空鏈＋(0,None) 通過", True)
    except Exception:  # noqa: BLE001
        record("空鏈＋(0,None) 通過", False)

    # ── M#1 錨點強制 ─────────────────────────────────────────────
    expect_chain_code("M#1 缺兩個錨點 → ANCHOR_REQUIRED", "AUDIT_CHAIN_ANCHOR_REQUIRED",
                      lambda: verify_chain([e1, e2, e3]))
    expect_chain_code("M#1 缺 count 錨點 → ANCHOR_REQUIRED", "AUDIT_CHAIN_ANCHOR_REQUIRED",
                      lambda: verify_chain([e1, e2, e3], expected_tail_hash=TAIL))
    expect_chain_code("M#1 缺 tail 錨點 → ANCHOR_REQUIRED", "AUDIT_CHAIN_ANCHOR_REQUIRED",
                      lambda: verify_chain([e1, e2, e3], expected_count=3))
    expect_chain_code("M#1 count 非 int → ANCHOR_REQUIRED", "AUDIT_CHAIN_ANCHOR_REQUIRED",
                      lambda: verify_chain([e1, e2, e3], expected_count="3", expected_tail_hash=TAIL))
    # 竄改偵測（帶相符錨點）
    expect_raises("竄改 action → broken", AuditChainBroken, lambda: vc([e1, _dc.replace(e2, action="DROP"), e3]))
    expect_raises("竄改 entry_hash → broken", AuditChainBroken, lambda: vc([e1, _dc.replace(e2, entry_hash="0" * 64), e3]))
    expect_raises("竄改 masked_detail → broken", AuditChainBroken, lambda: vc([_dc.replace(e1, masked_detail={"x": 1}), e2, e3]))
    expect_chain_code("斷鏈 prev_hash（count=2）→ PREV_MISMATCH", "AUDIT_CHAIN_PREV_MISMATCH",
                      lambda: verify_chain([e2, e3], expected_count=2, expected_tail_hash=TAIL))
    # 刪尾（對原始錨點 3,TAIL）→ count 不符
    expect_chain_code("M#1 刪尾筆（對原錨點）→ COUNT_MISMATCH", "AUDIT_CHAIN_COUNT_MISMATCH",
                      lambda: vc([e1, e2]))
    # 錯誤 count（tail 相符但 count 宣稱 4）→ 只 count 守衛能抓
    expect_chain_code("M#count 宣稱 count=4（tail 相符）→ COUNT_MISMATCH", "AUDIT_CHAIN_COUNT_MISMATCH",
                      lambda: verify_chain([e1, e2, e3], expected_count=4, expected_tail_hash=TAIL))
    # 整段一致重算（內容竄改但鏈內自洽、count=3）→ 只 tail 守衛能抓
    f1 = _entry(None, action="HACKED"); f2 = _entry(f1.entry_hash, action="u"); f3 = _entry(f2.entry_hash, action="d")
    try:
        verify_chain([f1, f2, f3], expected_count=3, expected_tail_hash=f3.entry_hash)
        record("整段重算鏈內自洽（對自身錨點通過）", True)
    except Exception:  # noqa: BLE001
        record("整段重算鏈內自洽（對自身錨點通過）", False)
    expect_chain_code("M#1 整段重算（對原 tail 錨點）→ TAIL_MISMATCH", "AUDIT_CHAIN_TAIL_MISMATCH",
                      lambda: verify_chain([f1, f2, f3], expected_count=3, expected_tail_hash=TAIL))

    # ── 遮罩：允許清單（default-deny）設計 ──────────────────────
    raw = {
        # 允許清單內（結構性/操作性）→ 應保留
        "action": "login", "status": "active", "resource_type": "asset", "http_status": 200,
        "count": 3, "severity": "warning", "aggregate_version": 2,
        "resourceType": "deviceCamel",            # camelCase 正規化後命中 resource_type → 保留
        "resource/type": "deviceSlash",           # 分隔符正規化後命中 resource_type → 保留
        # 允許清單外（敏感＋自由文字＋未知命名）→ 應預設遮罩
        "password": "p@ss123", "token": "tok_secret", "ssn": "ssn-val-111", "ip": "10.0.0.5",
        "remote_address": "ra-10-0-0-9", "network_address": "na-192-168", "account_number": "acct-7788",
        "passcode": "pc-4242", "note": "freetext-note", "message": "freetext-msg", "name": "John Secret",
        "description": "desc-xyz", "sourceIp": "camelip001", "apiKey": "camkey006",
        "zxqwerty_unknown": "unknownval999",      # 完全未知命名 → 預設遮罩
        # 巢狀：允許父鍵內仍逐層套用（子層敏感鍵照樣遮）
        "changed_fields": [{"status": "ok", "password": "nestedleak777"}],
    }
    masked = mask_detail(raw)
    flat = str(masked)
    # 允許清單內保留
    record("allow 保留 action", masked["action"] == "login")
    record("allow 保留 status", masked["status"] == "active")
    record("allow 保留 resource_type", masked["resource_type"] == "asset")
    record("allow 保留 http_status/count/severity/aggregate_version",
           masked["http_status"] == 200 and masked["count"] == 3 and masked["severity"] == "warning" and masked["aggregate_version"] == 2)
    record("allow camelCase resourceType→resource_type 保留", masked["resourceType"] == "deviceCamel")
    record("allow 分隔符 resource/type→resource_type 保留", masked["resource/type"] == "deviceSlash")
    # 允許清單外（含敏感、自由文字、未知）預設遮罩，原值不外洩
    for leak in ("p@ss123", "tok_secret", "ssn-val-111", "10.0.0.5", "ra-10-0-0-9", "na-192-168",
                 "acct-7788", "pc-4242", "freetext-note", "freetext-msg", "John Secret", "desc-xyz",
                 "camelip001", "camkey006", "unknownval999", "nestedleak777"):
        record("default-deny 遮罩原值不外洩(%s)" % leak, leak not in flat)
    record("巢狀 changed_fields 內 status 保留", masked["changed_fields"][0]["status"] == "ok")
    record("巢狀 changed_fields 內 password 遮罩", masked["changed_fields"][0]["password"] == "[REDACTED]")
    record("遮罩：確定性", mask_detail(raw) == masked)
    record("遮罩：不修改原字典", raw["password"] == "p@ss123")

    e_sec = _entry(None, detail={"password": "zzz", "status": "active"})
    record("entry masked_detail 敏感遮罩", dict(e_sec.masked_detail).get("password") == "[REDACTED]")
    record("entry masked_detail 允許鍵保留", dict(e_sec.masked_detail).get("status") == "active")
    expect_raises("entry masked_detail 不可變（下標竄改→TypeError）", TypeError,
                  lambda: operator.setitem(e_sec.masked_detail, "x", 1))

    # ── JSON 安全（含 NaN/Infinity）＋去鈎 ──────────────────────
    expect_raises("detail bytearray → 拒", AuditValidationError, lambda: _entry(None, detail={"b": bytearray(b"x")}))
    expect_raises("detail bytes → 拒", AuditValidationError, lambda: _entry(None, detail={"b": b"x"}))
    expect_raises("detail set → 拒", AuditValidationError, lambda: _entry(None, detail={"s": {1, 2}}))
    expect_raises("detail NaN → 拒", AuditValidationError, lambda: _entry(None, detail={"v": float("nan")}))
    expect_raises("detail Infinity → 拒", AuditValidationError, lambda: _entry(None, detail={"v": float("inf")}))
    src = {"changed_fields": [1, 2, 3], "status": "v"}
    e_hook = _entry(None, detail=src)
    src["changed_fields"].append(999); src["status"] = "CHANGED"
    record("建 entry 後改原輸入不影響 masked_detail",
           list(e_hook.masked_detail["changed_fields"]) == [1, 2, 3] and e_hook.masked_detail["status"] == "v")

    # ── DENY：build_audit_entry ─────────────────────────────────
    base = dict(prev_hash=None, installation_id=INST, tenant_id=TEN, actor_id=ACTOR,
                actor_kind="principal", action="read", resource_type="asset",
                resource_id="r1", occurred_at=AT, detail={})

    def mk(**over):
        a = dict(base); a.update(over); return lambda: build_audit_entry(**a)

    expect_raises("deny actor_kind 非列舉", AuditValidationError, mk(actor_kind="hacker"))
    record("actor_kind 列舉對齊 0006", set(ACTOR_KINDS) == {"principal", "service", "system", "simulator"})
    expect_raises("deny installation_id 非 UUID", AuditValidationError, mk(installation_id="nope"))
    expect_raises("deny tenant_id 空", AuditValidationError, mk(tenant_id=""))
    expect_raises("deny actor_id 非 UUID", AuditValidationError, mk(actor_id="nope"))
    expect_raises("deny action 空", AuditValidationError, mk(action="  "))
    expect_raises("deny action 超過 96", AuditValidationError, mk(action="a" * 97))
    expect_raises("deny resource_type 空", AuditValidationError, mk(resource_type=""))
    expect_raises("deny resource_type 超過 64", AuditValidationError, mk(resource_type="t" * 65))
    expect_raises("deny resource_id 超過 128", AuditValidationError, mk(resource_id="x" * 129))
    expect_raises("deny occurred_at 空", AuditValidationError, mk(occurred_at=""))
    expect_raises("deny prev_hash 非 64hex", AuditValidationError, mk(prev_hash="zz"))
    expect_raises("deny detail 非 mapping", AuditValidationError, mk(detail=[1, 2]))
    try:
        a1 = build_audit_entry(prev_hash=None, installation_id=INST, tenant_id=TEN,
                               action="read", resource_type="asset", occurred_at=AT)
        record("allow 省略選填、actor_kind 預設 principal",
               a1.actor_kind == "principal" and a1.actor_id is None and a1.resource_id is None)
    except Exception as e:  # noqa: BLE001
        record("allow 省略選填 [%s]" % type(e).__name__, False)

    # ── outbox envelope（M#4 完整契約 + fullmatch + RFC3339）────
    env = build_envelope(event_id=EVID, event_type="safety.event.opened", schema_version=1,
                         installation_id=INST, tenant_id=TEN, site_id=None,
                         aggregate_type="safety_event", aggregate_id=AGG, aggregate_version=1,
                         occurred_at=AT, trace_id="trace-abc1", payload={"k": "v"})
    expected_keys = {"event_id", "event_type", "schema_version", "installation_id", "tenant_id",
                     "site_id", "aggregate_type", "aggregate_id", "aggregate_version",
                     "occurred_at", "trace_id", "payload"}
    record("envelope 欄位對齊契約", set(env.keys()) == expected_keys)
    record("envelope 值正確", env["event_id"] == EVID and env["aggregate_version"] == 1 and env["payload"] == {"k": "v"})
    record("envelope site_id None", env["site_id"] is None)

    ebase = dict(event_id=EVID, event_type="safety.event.opened", schema_version=1, installation_id=INST,
                 tenant_id=TEN, site_id=None, aggregate_type="agg", aggregate_id=AGG,
                 aggregate_version=1, occurred_at=AT, trace_id="trace-ab", payload={})

    def mke(**over):
        a = dict(ebase); a.update(over); return lambda: build_envelope(**a)

    expect_raises("deny event_id 省略", OutboxValidationError, mke(event_id=None))
    expect_raises("deny event_id 非 UUIDv7（v4）", OutboxValidationError, mke(event_id=INST))
    expect_raises("deny event_id 非 UUID", OutboxValidationError, mke(event_id="nope"))
    expect_raises("M#4 deny event_id 尾換行（fullmatch）", OutboxValidationError, mke(event_id=EVID + "\n"))
    expect_raises("M#4 deny installation_id 尾換行", OutboxValidationError, mke(installation_id=INST + "\n"))
    expect_raises("deny event_type 非 dotted", OutboxValidationError, mke(event_type="BadType"))
    expect_raises("deny event_type 太短", OutboxValidationError, mke(event_type="a"))
    expect_raises("deny event_type 超過 160", OutboxValidationError, mke(event_type="a.b" + "c" * 160))
    expect_raises("deny schema_version<1", OutboxValidationError, mke(schema_version=0))
    expect_raises("deny schema_version 非 int", OutboxValidationError, mke(schema_version="1"))
    expect_raises("deny aggregate_version<1", OutboxValidationError, mke(aggregate_version=0))
    expect_raises("deny aggregate_version 非 int", OutboxValidationError, mke(aggregate_version=1.5))
    expect_raises("deny aggregate_type 非 pattern('!')", OutboxValidationError, mke(aggregate_type="!"))
    expect_raises("deny aggregate_type 大寫", OutboxValidationError, mke(aggregate_type="Agg"))
    expect_raises("deny aggregate_id 非 UUID", OutboxValidationError, mke(aggregate_id="nope"))
    expect_raises("deny site_id 非 UUID", OutboxValidationError, mke(site_id="x"))
    expect_raises("deny occurred_at +08:00", OutboxValidationError, mke(occurred_at="2026-10-24T09:00:00+08:00"))
    expect_raises("deny occurred_at 無尾 Z", OutboxValidationError, mke(occurred_at="2026-10-24T09:00:00"))
    expect_raises("M#4 deny occurred_at 非法日期 2026-99-99", OutboxValidationError, mke(occurred_at="2026-99-99T99:99:99Z"))
    expect_raises("M#4 deny occurred_at 非法月 2026-13-01", OutboxValidationError, mke(occurred_at="2026-13-01T00:00:00Z"))
    expect_raises("deny trace_id 太短(<8)", OutboxValidationError, mke(trace_id="t" * 7))
    expect_raises("deny trace_id 太長(>64)", OutboxValidationError, mke(trace_id="t" * 65))
    expect_raises("deny payload 非 mapping", OutboxValidationError, mke(payload=[1]))
    expect_raises("deny payload 含 set", OutboxValidationError, mke(payload={"s": {1, 2}}))
    expect_raises("deny payload 含 bytes", OutboxValidationError, mke(payload={"b": b"x"}))
    expect_raises("M#3 deny payload 含 NaN", OutboxValidationError, mke(payload={"v": float("nan")}))
    try:
        record("allow trace_id 長度 8", build_envelope(**dict(ebase, trace_id="t" * 8))["trace_id"] == "t" * 8)
        record("allow trace_id 長度 64", build_envelope(**dict(ebase, trace_id="t" * 64))["trace_id"] == "t" * 64)
        record("allow site_id UUID", build_envelope(**dict(ebase, site_id=AGG))["site_id"] == AGG)
        record("allow occurred_at 小數秒 UTC Z", build_envelope(**dict(ebase, occurred_at="2026-10-24T09:00:00.123Z"))["occurred_at"].endswith("Z"))
    except Exception as e:  # noqa: BLE001
        record("allow envelope 邊界 [%s]" % type(e).__name__, False)
    psrc = {"items": [1, 2]}
    env_hook = build_envelope(**dict(ebase, payload=psrc)); psrc["items"].append(9)
    record("M#3 envelope payload 與輸入去鈎", env_hook["payload"]["items"] == [1, 2])

    # ── R4：Codex R3 五 Major＋一 Minor ─────────────────────────
    # #1 expected_tail_hash 型別/格式驗證（杜絕 AlwaysEqual 等 __eq__ 物件騙錨點）
    class _AlwaysEqual:
        def __eq__(self, o): return True
        def __ne__(self, o): return False

    class _AlwaysEqualHex(str):  # str 子類：長度/字元像 64-hex 卻覆寫 __ne__ 永遠相等
        def __ne__(self, o): return False
        def __eq__(self, o): return True
    expect_chain_code("R4#1 tail=AlwaysEqual 物件 → ANCHOR_REQUIRED", "AUDIT_CHAIN_ANCHOR_REQUIRED",
                      lambda: verify_chain([f1, f2, f3], expected_count=3, expected_tail_hash=_AlwaysEqual()))
    expect_chain_code("根治#1 tail=str 子類(AlwaysEqualHex) → ANCHOR_REQUIRED（嚴格型別拒 str 子類）",
                      "AUDIT_CHAIN_ANCHOR_REQUIRED",
                      lambda: verify_chain([f1, f2, f3], expected_count=3, expected_tail_hash=_AlwaysEqualHex("a" * 64)))
    expect_chain_code("R4#1 tail 非 str（int）→ ANCHOR_REQUIRED", "AUDIT_CHAIN_ANCHOR_REQUIRED",
                      lambda: verify_chain([e1, e2, e3], expected_count=3, expected_tail_hash=123))
    expect_chain_code("R4#1 tail 非 64hex（短）→ ANCHOR_REQUIRED", "AUDIT_CHAIN_ANCHOR_REQUIRED",
                      lambda: verify_chain([e1, e2, e3], expected_count=3, expected_tail_hash="abc"))
    # 正宗 str 之正確 tail 仍通過（確保嚴格型別未誤殺合法鏈）
    try:
        verify_chain([e1, e2, e3], expected_count=3, expected_tail_hash=str(TAIL))
        record("根治#1 正宗 str 正確 tail 仍通過", True)
    except Exception:  # noqa: BLE001
        record("根治#1 正宗 str 正確 tail 仍通過", False)

    # ── 根因硬化：殺「惡意物件偽造」整類 ────────────────────────
    # 攻擊1：中段竄改 action 並把 entry_hash 換成覆寫 __ne__ 的 str 子類（count/tail 不變）→ 應被每筆 hash 嚴格型別守衛擋
    forged_hash = _AlwaysEqualHex(e2.entry_hash)  # str 子類，值等於真 hash 但 __ne__ 永遠 False
    forged_e2 = _dc.replace(e2, action="FORGED", entry_hash=forged_hash)
    expect_chain_code("硬化#1 中段 entry_hash 用 str 子類偽造 → HASH_TYPE", "AUDIT_CHAIN_HASH_TYPE",
                      lambda: verify_chain([e1, forged_e2, e3], expected_count=3, expected_tail_hash=TAIL))
    # prev_hash 用 str 子類偽造 → PREV_TYPE
    forged_prev = _dc.replace(e2, prev_hash=_AlwaysEqualHex(e1.entry_hash))
    expect_chain_code("硬化#1 中段 prev_hash 用 str 子類偽造 → PREV_TYPE", "AUDIT_CHAIN_PREV_TYPE",
                      lambda: verify_chain([e1, forged_prev, e3], expected_count=3, expected_tail_hash=TAIL))
    record("硬化#1 建鏈 entry_hash/prev_hash 皆正宗 str（type is str）",
           type(e2.entry_hash) is str and type(e2.prev_hash) is str)

    # 攻擊2：FlipMap.items() 第一次給安全字串、第二次給 bytes；物化快照後驗證與輸出應一致（不得輸出 bytes）
    class _FlipMap(Mapping):
        def __init__(self): self._n = 0

        def __iter__(self): return iter(self._snapshot().keys())

        def __len__(self): return 1

        def __getitem__(self, k): return self._snapshot()[k]

        def _snapshot(self):
            return {"status": "safe"}

        def items(self):
            self._n += 1
            return {"status": "safe" if self._n == 1 else b"evilbytes"}.items()
    # build_envelope：一次性物化後若那次拿到 bytes→拒；拿到安全值→輸出不含 bytes。兩情形都不得輸出非 JSON-safe。
    fm_env = build_envelope(**dict(ebase, payload=_FlipMap()))
    record("硬化#2 FlipMap payload 輸出不含 bytes（物化快照一致）",
           "evilbytes" not in repr(fm_env["payload"]) and isinstance(fm_env["payload"].get("status"), str))
    # build_audit_entry 同理（detail 物化快照）
    fm_entry = build_audit_entry(prev_hash=None, installation_id=INST, tenant_id=TEN, action="read",
                                 resource_type="asset", occurred_at=AT, detail=_FlipMap())
    record("硬化#2 FlipMap detail 入條目不含 bytes", "evilbytes" not in repr(dict(fm_entry.masked_detail)))

    # ── R7 全面正規化：3 組攻擊向量 ──────────────────────────────
    class _AlwaysEqualInt(int):
        def __new__(cls, v): return int.__new__(cls, v)
        def __eq__(self, o): return True
        def __ne__(self, o): return False
        def __lt__(self, o): return False
        def __hash__(self): return 0
    # 攻擊A：count 用 AlwaysEqualInt、genesis 用 AlwaysEqual 保留原 tail，刪頭 → ANCHOR_REQUIRED（真 int + genesis 嚴驗）
    expect_chain_code("R7-A count=AlwaysEqualInt(2) → ANCHOR_REQUIRED（拒 int 子類）", "AUDIT_CHAIN_ANCHOR_REQUIRED",
                      lambda: verify_chain([e2, e3], expected_count=_AlwaysEqualInt(2), expected_tail_hash=TAIL))
    expect_chain_code("R7-A genesis=AlwaysEqual() 物件 → ANCHOR_REQUIRED（genesis 嚴驗 str/None）", "AUDIT_CHAIN_ANCHOR_REQUIRED",
                      lambda: verify_chain([e2, e3], expected_count=2, expected_tail_hash=TAIL, genesis_prev_hash=_AlwaysEqual()))
    # 攻擊B：proxy entry 之 entry_hash「前讀偽造 str 子類、後讀原值」→ read-once 用首讀偽造 → HASH_TYPE
    class _FlipEntry:
        def __init__(self, real):
            self._real = real
            self._n = 0
            for f in ("installation_id", "tenant_id", "actor_id", "actor_kind", "action",
                      "resource_type", "resource_id", "occurred_at", "prev_hash", "masked_detail"):
                setattr(self, f, getattr(real, f))

        @property
        def entry_hash(self):
            self._n += 1
            return _AlwaysEqualHex(self._real.entry_hash) if self._n <= 2 else self._real.entry_hash
    flip_e1 = _FlipEntry(e1)
    expect_chain_code("R8 proxy entry（非正宗 AuditEntry）→ ENTRY_TYPE", "AUDIT_CHAIN_ENTRY_TYPE",
                      lambda: verify_chain([flip_e1, e2, e3], expected_count=3, expected_tail_hash=TAIL))
    # 攻擊C：scalar 子類繞契約（envelope schema_version/aggregate_version 用 AlwaysEqualInt、actor_kind 用 str 子類）
    expect_raises("R7-C envelope schema_version=AlwaysEqualInt(0) → 拒（真 int）", OutboxValidationError,
                  mke(schema_version=_AlwaysEqualInt(0)))
    expect_raises("R7-C envelope aggregate_version=AlwaysEqualInt(0) → 拒（真 int）", OutboxValidationError,
                  mke(aggregate_version=_AlwaysEqualInt(0)))
    expect_raises("R7-C audit actor_kind=str 子類 'hacker' → 拒（正規化真 str 後查列舉）", AuditValidationError,
                  lambda: build_audit_entry(prev_hash=None, installation_id=INST, tenant_id=TEN,
                                            actor_kind=_AlwaysEqualHex("hacker"), action="read",
                                            resource_type="asset", occurred_at=AT))
    expect_raises("R7-C envelope event_type=str 子類超長 → 拒（正規化真 str 後查長度）", OutboxValidationError,
                  mke(event_type=_AlwaysEqualHex("a." + "b" * 200)))

    # ── R8 類別性根治：entries 必為正宗 frozen AuditEntry 實例 ────
    import types as _types

    class _FlipActionEntry:
        """驗時 action read 給合法值、驗後把 action 刪除（Codex R7 探針：verify PASS → post DELETE）。非 AuditEntry。"""
        def __init__(self, real):
            for f in ("installation_id", "tenant_id", "actor_id", "actor_kind", "action",
                      "resource_type", "resource_id", "occurred_at", "prev_hash", "entry_hash", "masked_detail"):
                object.__setattr__(self, f, getattr(real, f))
    flip_act = _FlipActionEntry(e1)
    expect_chain_code("R8 FlipActionEntry（鴨子型別）→ ENTRY_TYPE", "AUDIT_CHAIN_ENTRY_TYPE",
                      lambda: verify_chain([flip_act, e2, e3], expected_count=3, expected_tail_hash=TAIL))
    # 非 AuditEntry 型別（namedtuple 具同名欄位）→ ENTRY_TYPE
    _NT = _types.SimpleNamespace
    duck = _NT(installation_id=e1.installation_id, tenant_id=e1.tenant_id, actor_id=e1.actor_id,
               actor_kind=e1.actor_kind, action=e1.action, resource_type=e1.resource_type,
               resource_id=e1.resource_id, occurred_at=e1.occurred_at, prev_hash=e1.prev_hash,
               entry_hash=e1.entry_hash, masked_detail=e1.masked_detail)
    expect_chain_code("R8 SimpleNamespace 鴨子型別 → ENTRY_TYPE", "AUDIT_CHAIN_ENTRY_TYPE",
                      lambda: verify_chain([duck, e2, e3], expected_count=3, expected_tail_hash=TAIL))

    # AuditEntry 子類 → type() is AuditEntry 為 False → ENTRY_TYPE（拒子類）
    import modules.audit.domain as _D2

    class _SubEntry(_D2.AuditEntry):
        pass
    sub = _SubEntry(installation_id=e1.installation_id, tenant_id=e1.tenant_id, actor_id=e1.actor_id,
                    actor_kind=e1.actor_kind, action=e1.action, resource_type=e1.resource_type,
                    resource_id=e1.resource_id, occurred_at=e1.occurred_at, prev_hash=e1.prev_hash,
                    entry_hash=e1.entry_hash, masked_detail=e1.masked_detail)
    expect_chain_code("R8 AuditEntry 子類 → ENTRY_TYPE（type() is AuditEntry 拒子類）", "AUDIT_CHAIN_ENTRY_TYPE",
                      lambda: verify_chain([sub, e2, e3], expected_count=3, expected_tail_hash=TAIL))
    # build_audit_entry 回傳正宗 frozen AuditEntry（type 精確相符）
    record("R8 build_audit_entry 回傳正宗 AuditEntry（type 精確）", type(e1) is _D2.AuditEntry)
    # 正宗 AuditEntry 合法鏈仍通過（型別守衛未誤殺）
    try:
        verify_chain([e1, e2, e3], expected_count=3, expected_tail_hash=TAIL)
        record("R8 正宗 AuditEntry 合法鏈仍通過", True)
    except Exception:  # noqa: BLE001
        record("R8 正宗 AuditEntry 合法鏈仍通過", False)
    # #2 任意分隔符遮罩（/、TAB、LF、:、;）
    sep = mask_detail({"api/key": "sepv001", "access\ttoken": "sepv002", "source\nip": "sepv003",
                       "api:key": "sepv004", "x;cvv": "sepv005"})
    for leak in ("sepv001", "sepv002", "sepv003", "sepv004", "sepv005"):
        record("R4#2 分隔符繞過已堵(%s)" % leak, leak not in str(sep))
    # #3 event_type 上限對齊 128
    record("R4#3 event_type 長度 128 允許", build_envelope(**dict(ebase, event_type="a." + "b" * 126))["event_type"][:2] == "a.")
    expect_raises("R4#3 event_type 長度 129 拒（對齊 varchar128）", OutboxValidationError,
                  mke(event_type="a." + "b" * 127))
    # #4 audit occurred_at 需可解析 RFC3339
    expect_raises("R4#4 audit occurred_at 'not-a-date' 拒", AuditValidationError, mk(occurred_at="not-a-date"))
    expect_raises("R4#4 audit occurred_at '2026-99-99T00:00:00Z' 拒", AuditValidationError, mk(occurred_at="2026-99-99T00:00:00Z"))
    expect_raises("根治#2 audit occurred_at date-only '2026-10-24' 拒", AuditValidationError, mk(occurred_at="2026-10-24"))
    expect_raises("根治#2 audit occurred_at 無時區 '2026-10-24T09:00:00' 拒", AuditValidationError, mk(occurred_at="2026-10-24T09:00:00"))
    try:
        record("R4#4 audit occurred_at 帶時區 offset 允許",
               build_audit_entry(prev_hash=None, installation_id=INST, tenant_id=TEN, action="read",
                                 resource_type="asset", occurred_at="2026-10-24T09:00:00+08:00").occurred_at.endswith("+08:00"))
        record("根治#2 audit occurred_at 帶 Z 允許",
               build_audit_entry(prev_hash=None, installation_id=INST, tenant_id=TEN, action="read",
                                 resource_type="asset", occurred_at="2026-10-24T09:00:00Z").occurred_at.endswith("Z"))
    except Exception as e:  # noqa: BLE001
        record("R4#4 audit occurred_at offset/Z 允許 [%s]" % type(e).__name__, False)
    # Minor 公開 mask_detail 保證 JSON-safe（放行路徑拒 NaN/Infinity/bytes/set）
    expect_raises("Minor mask_detail 允許鍵值 NaN 拒", AuditValidationError, lambda: mask_detail({"count": float("nan")}))
    expect_raises("Minor mask_detail 允許鍵值 Infinity 拒", AuditValidationError, lambda: mask_detail({"count": float("inf")}))
    expect_raises("Minor mask_detail 允許鍵值 bytes 拒", AuditValidationError, lambda: mask_detail({"status": b"x"}))
    expect_raises("Minor mask_detail 允許鍵值 set 拒", AuditValidationError, lambda: mask_detail({"tags": {1, 2}}))
    record("Minor mask_detail 非允許鍵之 bytes 值被遮罩（不檢查）", mask_detail({"blob": b"x"})["blob"] == "[REDACTED]")

    # ── DEPENDENCY ──────────────────────────────────────────────
    import inspect as _insp
    src2 = _insp.getsource(D)
    record("dependency 純標準庫（無第三方）",
           all(x not in src2 for x in ("import requests", "import psycopg", "from psycopg", "import sqlalchemy", "import pydantic")))

    ok = all(r[1] for r in results)
    for name, passed in results:
        if not passed:
            print("FAIL:", name, flush=True)
    print("\n==== 總結 %d/%d PASS ====" % (sum(1 for x in results if x[1]), len(results)), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
