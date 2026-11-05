#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T13 outbox publisher wiring 承重（無 DB、無容器；assert-based、exit 0/1）。

接線層測試：application.enqueue_event + publish_pending + ForbiddenExternalDispatch。
涵蓋 allow / deny / dependency / red-line（故意違規活證）。
對應 frozen intent PLATFORM-T13-PUBLISHER-WIRING-20261105 A3。
"""
from __future__ import annotations

import sys
from pathlib import Path

for _s in ("stdout", "stderr"):
    try:
        getattr(sys, _s).reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

PLATFORM_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PLATFORM_ROOT))

import modules.outbox.application as APP  # noqa: E402
from modules.audit.domain import OutboxValidationError  # noqa: E402
from modules.outbox.adapters.memory import FakeDispatcher, InMemoryOutboxRepository  # noqa: E402
from modules.outbox.application import (  # noqa: E402
    ForbiddenExternalDispatch,
    MalformedEnvelope,
    enqueue_event,
    publish_pending,
)

INST = "11111111-1111-1111-8111-111111111111"
TEN = "22222222-2222-2222-8222-222222222222"
AGG = "33333333-3333-3333-8333-333333333333"
E1 = "01810000-0000-7000-8000-000000000001"  # UUIDv7 shape
E2 = "01810000-0000-7000-8000-000000000002"
E_SOS = "01810000-0000-7000-8000-00000000005505"[:36]  # trim to 36
E_FAIL = "01810000-0000-7000-8000-00000000f4ed"[:36]
NOW_UTC = "2026-11-05T00:00:00Z"
NOW_PUB = "2026-11-05T00:00:30Z"
TRACE = "trace-publisher-wiring-r1"

results: list[tuple[str, bool]] = []


def record(name: str, ok: bool) -> None:
    results.append((name, bool(ok)))


def expect_raises(name, exc, fn):
    try:
        fn()
    except exc:
        record(name, True)
    except Exception as e:  # noqa: BLE001
        record(f"{name} [wrong-exc:{type(e).__name__}]", False)
    else:
        record(f"{name} [no-raise]", False)


def _mk_envelope_kwargs(**over):
    base = dict(
        event_id=E1, event_type="asset.binding.created",
        installation_id=INST, tenant_id=TEN,
        aggregate_type="asset", aggregate_id=AGG, aggregate_version=1,
        occurred_at=NOW_UTC, trace_id=TRACE, payload={"status": "ok"},
    )
    base.update(over)
    return base


def main() -> int:
    # ── ALLOW ───────────────────────────────────────────────────
    repo = InMemoryOutboxRepository()
    env1 = enqueue_event(repo, **_mk_envelope_kwargs(event_id=E1))
    env2 = enqueue_event(repo, **_mk_envelope_kwargs(
        event_id=E2, event_type="asset.binding.updated",
        occurred_at="2026-11-05T00:00:10Z"))
    record("allow A3.1 repo 共 2 筆", repo.row_count() == 2)
    record("allow A3.1 env1 event_id 正確", env1["event_id"] == E1)
    record("allow A3.1 env1 schema_version=1 預設", env1["schema_version"] == 1)
    record("allow A3.1 env2 payload snapshot", env2["payload"] == {"status": "ok"})

    pending = tuple(repo.iter_unpublished(installation_id=INST, tenant_id=TEN))
    record("allow A3.1 iter_unpublished 2 筆依時間序",
           len(pending) == 2 and pending[0]["event_id"] == E1 and pending[1]["event_id"] == E2)

    disp = FakeDispatcher()
    stats = publish_pending(repo, disp, installation_id=INST, tenant_id=TEN, now_rfc3339=NOW_PUB)
    record("allow A3.1 publish_pending published=2", stats == {"published": 2, "failed": 0, "refused": 0})
    record("allow A3.1 dispatcher 收到 2 筆", len(disp.delivered) == 2)
    record("allow A3.1 repo.published_at(E1) 已設", repo.published_at(E1) == NOW_PUB)
    record("allow A3.1 repo.published_at(E2) 已設", repo.published_at(E2) == NOW_PUB)

    # idempotent：再跑一次 → 已無未發
    stats2 = publish_pending(repo, disp, installation_id=INST, tenant_id=TEN, now_rfc3339=NOW_PUB)
    record("allow A3.1 idempotent 第二次 published=0",
           stats2 == {"published": 0, "failed": 0, "refused": 0})
    record("allow A3.1 idempotent dispatcher 不重發", len(disp.delivered) == 2)

    # 不同 scope 隔離
    other_ten = "44444444-4444-4444-8444-444444444444"
    record("isolation A3.4 不同 tenant 未發為空",
           tuple(repo.iter_unpublished(installation_id=INST, tenant_id=other_ten)) == ())

    # ── DENY（domain 層契約拒）─────────────────────────────────
    expect_raises("deny A3.2 非 UUIDv7 event_id 拒", OutboxValidationError,
                  lambda: enqueue_event(repo, **_mk_envelope_kwargs(event_id="not-a-uuid")))
    expect_raises("deny A3.2 event_type 單段不含 dot 拒", OutboxValidationError,
                  lambda: enqueue_event(repo, **_mk_envelope_kwargs(event_type="plain", event_id=E2.replace("002", "003"))))
    expect_raises("deny A3.2 aggregate_version=0 拒", OutboxValidationError,
                  lambda: enqueue_event(repo, **_mk_envelope_kwargs(event_id=E2.replace("002", "004"), aggregate_version=0)))
    expect_raises("deny A3.2 occurred_at date-only 拒", OutboxValidationError,
                  lambda: enqueue_event(repo, **_mk_envelope_kwargs(event_id=E2.replace("002", "005"), occurred_at="2026-11-05")))
    expect_raises("deny A3.2 payload 含 bytes 拒", OutboxValidationError,
                  lambda: enqueue_event(repo, **_mk_envelope_kwargs(event_id=E2.replace("002", "006"), payload={"blob": b"x"})))

    # ── RED-LINE：ForbiddenExternalDispatch（故意違規活證）─────
    sos_repo = InMemoryOutboxRepository()
    sos_env_id = "01810000-0000-7000-8000-000000000050"
    enqueue_event(sos_repo, **_mk_envelope_kwargs(
        event_id=sos_env_id, event_type="safety.sos.triggered",
        occurred_at=NOW_UTC, payload={"severity": "critical"}))
    sos_disp = FakeDispatcher()
    try:
        publish_pending(sos_repo, sos_disp, installation_id=INST, tenant_id=TEN, now_rfc3339=NOW_PUB)
        record("red-line A3.3 publish_pending 對 safety.sos.* 必擲 ForbiddenExternalDispatch [no-raise]",
               False)
    except ForbiddenExternalDispatch as ex:
        record("red-line A3.3 擲 ForbiddenExternalDispatch", True)
        record("red-line A3.3 exc.event_id 正確", ex.event_id == sos_env_id)
        record("red-line A3.3 exc.event_type 正確", ex.event_type == "safety.sos.triggered")
    except Exception as e:  # noqa: BLE001
        record(f"red-line A3.3 擲 ForbiddenExternalDispatch [wrong-exc:{type(e).__name__}]", False)
    # 關鍵：envelope 必須保留未發
    record("red-line A3.3 SOS envelope 保留未發（published_at IS NULL）",
           sos_repo.published_at(sos_env_id) is None)
    record("red-line A3.3 dispatcher 未接收 SOS envelope", len(sos_disp.delivered) == 0)

    # 混合情境：前面 2 筆合法 + 第 3 筆 SOS → 紅線應在第 3 筆時中止，前 2 筆已發
    mix_repo = InMemoryOutboxRepository()
    m1 = "01810000-0000-7000-8000-00000000f001"
    m2 = "01810000-0000-7000-8000-00000000f002"
    m_sos = "01810000-0000-7000-8000-00000000f0f0"
    enqueue_event(mix_repo, **_mk_envelope_kwargs(event_id=m1, occurred_at="2026-11-05T01:00:00Z"))
    enqueue_event(mix_repo, **_mk_envelope_kwargs(event_id=m2, occurred_at="2026-11-05T01:01:00Z"))
    enqueue_event(mix_repo, **_mk_envelope_kwargs(
        event_id=m_sos, event_type="safety.sos.alerted",
        occurred_at="2026-11-05T01:02:00Z"))
    mix_disp = FakeDispatcher()
    try:
        publish_pending(mix_repo, mix_disp, installation_id=INST, tenant_id=TEN, now_rfc3339=NOW_PUB)
        record("red-line A3.3 混合情境 [no-raise]", False)
    except ForbiddenExternalDispatch:
        record("red-line A3.3 混合情境 於 SOS 時擲 ForbiddenExternalDispatch", True)
    record("red-line A3.3 混合情境 前 2 筆已 publish",
           mix_repo.published_at(m1) == NOW_PUB and mix_repo.published_at(m2) == NOW_PUB)
    record("red-line A3.3 混合情境 SOS 筆保留未發", mix_repo.published_at(m_sos) is None)

    # ── FAILURE HANDLING（dispatcher 失敗一筆 → 保留未發、繼續下一筆）─────
    fail_repo = InMemoryOutboxRepository()
    f1 = "01810000-0000-7000-8000-00000000d001"
    f2 = "01810000-0000-7000-8000-00000000d002"
    enqueue_event(fail_repo, **_mk_envelope_kwargs(event_id=f1, occurred_at="2026-11-05T02:00:00Z"))
    enqueue_event(fail_repo, **_mk_envelope_kwargs(event_id=f2, occurred_at="2026-11-05T02:01:00Z"))
    fail_disp = FakeDispatcher(fail_on={f1})
    stats_fail = publish_pending(fail_repo, fail_disp, installation_id=INST, tenant_id=TEN,
                                 now_rfc3339=NOW_PUB)
    record("failure A3.1 失敗一筆 → failed=1 published=1",
           stats_fail == {"published": 1, "failed": 1, "refused": 0})
    record("failure A3.1 失敗筆保留未發", fail_repo.published_at(f1) is None)
    record("failure A3.1 成功筆 published_at 設", fail_repo.published_at(f2) == NOW_PUB)

    # ── R2 Codex Major#1：複合鍵 (tenant_id, event_id) ──────────
    # 同一 event_id 在不同 tenant 必須各自獨立追蹤 published_at（對齊 UNIQUE(tenant_id, event_id)）。
    ct_repo = InMemoryOutboxRepository()
    shared_eid = "01810000-0000-7000-8000-00000000c011"
    ten_a = "aaaaaaaa-aaaa-aaaa-8aaa-aaaaaaaaaaaa"
    ten_b = "bbbbbbbb-bbbb-bbbb-8bbb-bbbbbbbbbbbb"
    enqueue_event(ct_repo, **_mk_envelope_kwargs(
        event_id=shared_eid, tenant_id=ten_a, occurred_at="2026-11-05T03:00:00Z"))
    enqueue_event(ct_repo, **_mk_envelope_kwargs(
        event_id=shared_eid, tenant_id=ten_b, occurred_at="2026-11-05T03:00:01Z"))
    record("R2.Major#1 複合鍵 ct_repo 兩 tenant 各見其未發",
           len(tuple(ct_repo.iter_unpublished(installation_id=INST, tenant_id=ten_a))) == 1
           and len(tuple(ct_repo.iter_unpublished(installation_id=INST, tenant_id=ten_b))) == 1)
    r1 = ct_repo.mark_published(event_id=shared_eid, tenant_id=ten_a, published_at="2026-11-05T03:05:00Z")
    r2 = ct_repo.mark_published(event_id=shared_eid, tenant_id=ten_b, published_at="2026-11-05T03:06:00Z")
    record("R2.Major#1 複合鍵 tenant_a mark_published 回 True", r1 is True)
    record("R2.Major#1 複合鍵 tenant_b mark_published 回 True（不被 tenant_a 的 key 污染）", r2 is True)
    record("R2.Major#1 複合鍵 tenant_a 的 published_at 正確",
           ct_repo.published_at(shared_eid, tenant_id=ten_a) == "2026-11-05T03:05:00Z")
    record("R2.Major#1 複合鍵 tenant_b 的 published_at 正確",
           ct_repo.published_at(shared_eid, tenant_id=ten_b) == "2026-11-05T03:06:00Z")
    # idempotent：同 tenant 再標為 False
    record("R2.Major#1 複合鍵 tenant_a 第二次 mark_published 回 False",
           ct_repo.mark_published(event_id=shared_eid, tenant_id=ten_a, published_at="2026-11-05T03:07:00Z") is False)

    # ── R2 Codex Major#2：紅線 fail-closed（大小寫 key + str 子類/非 str 值）─────────
    # (a) key "EVENT_TYPE" 大寫：publish_pending 透過 case-insensitive 掃出 event_type，仍能偵測 SOS
    class UpperKeyRepo:
        def __init__(self): self.calls = []
        def iter_unpublished(self, **_):
            return ({"EVENT_TYPE": "safety.sos.triggered", "event_id": "x", "tenant_id": TEN}, )
        def mark_published(self, **kw):
            self.calls.append(kw); return True
        def append(self, *_a, **_k): pass
    upr = UpperKeyRepo()
    upd = FakeDispatcher()
    try:
        publish_pending(upr, upd, installation_id=INST, tenant_id=TEN, now_rfc3339=NOW_PUB)
        record("R2.Major#2 upper-case key 'EVENT_TYPE' 應擲 ForbiddenExternalDispatch [no-raise]", False)
    except ForbiddenExternalDispatch as ex:
        record("R2.Major#2 upper-case key 'EVENT_TYPE' 擲 ForbiddenExternalDispatch", True)
        record("R2.Major#2 upper-case key 正規化後 event_type 為 lowercase",
               ex.event_type == "safety.sos.triggered")
    except Exception as e:  # noqa: BLE001
        record(f"R2.Major#2 upper-case key [wrong-exc:{type(e).__name__}]", False)
    record("R2.Major#2 upper-case key dispatcher 未接收", len(upd.delivered) == 0)
    record("R2.Major#2 upper-case key repo.mark_published 未被呼叫", len(upr.calls) == 0)

    # (b) 混合大小寫值 'SAFETY.SOS.TRIGGERED'：canonical lowercase 後應命中 SOS prefix
    for upper_val in ("SAFETY.SOS.TRIGGERED", "safety.SOS.triggered", "Safety.Sos.Alerted"):
        class R:
            def __init__(self, et): self.et = et
            def iter_unpublished(self, **_):
                return ({"event_type": self.et, "event_id": "x", "tenant_id": TEN}, )
            def mark_published(self, **kw): return True
            def append(self, *_a, **_k): pass
        rr = R(upper_val)
        dd = FakeDispatcher()
        try:
            publish_pending(rr, dd, installation_id=INST, tenant_id=TEN, now_rfc3339=NOW_PUB)
            record(f"R2.Major#2 upper-case value {upper_val!r} 應擲 ForbiddenExternalDispatch [no-raise]", False)
        except ForbiddenExternalDispatch:
            record(f"R2.Major#2 upper-case value {upper_val!r} 擲 ForbiddenExternalDispatch", True)
            record(f"R2.Major#2 upper-case value {upper_val!r} dispatcher 未接收", len(dd.delivered) == 0)

    # (c) str 子類攻擊：event_type 為 str 子類 → str() 轉純 str → lower → 正規比對仍擲紅線
    class EvilStr(str):
        def __eq__(self, other):
            return False  # 覆寫相等；canonical 以 str.__eq__ 比較後應仍能偵測
    evil_sos = EvilStr("safety.sos.triggered")
    class EvilRepo:
        def iter_unpublished(self, **_):
            return ({"event_type": evil_sos, "event_id": "x", "tenant_id": TEN}, )
        def mark_published(self, **_k): return True
        def append(self, *_a, **_k): pass
    try:
        publish_pending(EvilRepo(), FakeDispatcher(), installation_id=INST, tenant_id=TEN, now_rfc3339=NOW_PUB)
        record("R2.Major#2 str 子類 EvilStr 應擲 ForbiddenExternalDispatch [no-raise]", False)
    except ForbiddenExternalDispatch:
        record("R2.Major#2 str 子類 EvilStr 擲 ForbiddenExternalDispatch", True)

    # (d) 完全缺 event_type / 非 str 值：fail-closed → MalformedEnvelope（整段中止、不遞送）
    class NoEtRepo:
        def iter_unpublished(self, **_):
            return ({"event_id": "x", "tenant_id": TEN, "foo": "bar"}, )
        def mark_published(self, **_k): return True
        def append(self, *_a, **_k): pass
    no_et_disp = FakeDispatcher()
    try:
        publish_pending(NoEtRepo(), no_et_disp, installation_id=INST, tenant_id=TEN, now_rfc3339=NOW_PUB)
        record("R2.Major#2 缺 event_type 應擲 MalformedEnvelope [no-raise]", False)
    except MalformedEnvelope:
        record("R2.Major#2 缺 event_type 擲 MalformedEnvelope（fail-closed）", True)
    record("R2.Major#2 缺 event_type dispatcher 未接收", len(no_et_disp.delivered) == 0)

    class NonStrEtRepo:
        def iter_unpublished(self, **_):
            return ({"event_type": 123, "event_id": "x", "tenant_id": TEN}, )
        def mark_published(self, **_k): return True
        def append(self, *_a, **_k): pass
    non_str_disp = FakeDispatcher()
    try:
        publish_pending(NonStrEtRepo(), non_str_disp, installation_id=INST, tenant_id=TEN, now_rfc3339=NOW_PUB)
        record("R2.Major#2 非 str event_type (int) 應擲 MalformedEnvelope [no-raise]", False)
    except MalformedEnvelope:
        record("R2.Major#2 非 str event_type (int) 擲 MalformedEnvelope（fail-closed）", True)
    record("R2.Major#2 非 str event_type dispatcher 未接收", len(non_str_disp.delivered) == 0)

    # ── DEPENDENCY ─────────────────────────────────────────────
    import inspect
    src = inspect.getsource(APP)
    record("dependency A3.4 outbox.application 不 import requests",
           "import requests" not in src and "from requests" not in src)
    record("dependency A3.4 outbox.application 不 import sqlalchemy",
           "import sqlalchemy" not in src and "from sqlalchemy" not in src)
    record("dependency A3.4 outbox.application 不 import psycopg",
           "import psycopg" not in src and "from psycopg" not in src)
    record("dependency A3.4 outbox.application 僅 import audit.domain + .ports",
           "from ..audit.domain import build_envelope" in src and "from .ports import" in src)

    ok = all(r[1] for r in results)
    for name, passed in results:
        if not passed:
            print("FAIL:", name, flush=True)
    print(f"\n==== outbox publisher wiring 總結 {sum(1 for x in results if x[1])}/{len(results)} PASS ====",
          flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
