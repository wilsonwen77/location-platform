#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T13 audit publisher wiring 承重（無 DB、無容器；assert-based、exit 0/1）。

接線層測試：application.append_action + ports.AuditRepository + adapters.memory.InMemoryAuditRepository。
涵蓋 allow / deny / dependency / mutation。對應 frozen intent PLATFORM-T13-PUBLISHER-WIRING-20261105 A2。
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

import modules.audit.application as APP  # noqa: E402
from modules.audit.application import append_action  # noqa: E402
from modules.audit.domain import (  # noqa: E402
    AuditEntry,
    AuditValidationError,
    compute_chain_commitment,
    verify_chain,
)
from modules.audit.adapters.memory import InMemoryAuditRepository  # noqa: E402

INST = "11111111-1111-1111-8111-111111111111"
TEN = "22222222-2222-2222-8222-222222222222"
NOW = "2026-11-05T08:00:00+08:00"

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


def main() -> int:
    # ── ALLOW ───────────────────────────────────────────────────
    repo = InMemoryAuditRepository()
    e1 = append_action(repo, installation_id=INST, tenant_id=TEN, action="login",
                       resource_type="session", occurred_at=NOW,
                       actor_id="33333333-3333-3333-8333-333333333333",
                       detail={"ip": "203.0.113.4"})
    record("allow A2.1 第一筆 entry 是正宗 AuditEntry", type(e1) is AuditEntry)
    record("allow A2.1 第一筆 prev_hash None", e1.prev_hash is None)
    record("allow A2.1 repo.latest 等於剛插入", repo.latest(installation_id=INST, tenant_id=TEN) is e1)

    e2 = append_action(repo, installation_id=INST, tenant_id=TEN, action="read",
                       resource_type="asset", occurred_at=NOW,
                       resource_id="asset-001", detail={"path": "/v1/assets/asset-001"})
    record("allow A2.1 第二筆 prev_hash 鏈結", e2.prev_hash == e1.entry_hash)
    record("allow A2.1 repo.latest 更新為 e2", repo.latest(installation_id=INST, tenant_id=TEN) is e2)
    record("allow A2.1 iter_scope 2 筆插入順序",
           tuple(repo.iter_scope(installation_id=INST, tenant_id=TEN)) == (e1, e2))

    # ── CHAIN VERIFY（整段鏈過得了 domain verify_chain）────────────
    scope = repo.iter_scope(installation_id=INST, tenant_id=TEN)
    commit = compute_chain_commitment(scope)
    try:
        verify_chain(scope, expected_count=commit["count"], expected_tail_hash=commit["tail_hash"])
        record("chain allow verify_chain 合法鏈 pass", True)
    except Exception as ex:  # noqa: BLE001
        record(f"chain allow verify_chain 合法鏈 pass [raise:{type(ex).__name__}]", False)

    # ── MASK（遮罩由 domain 處理，接線層需確保 detail 原值未被存入 masked_detail）──
    e3 = append_action(repo, installation_id=INST, tenant_id=TEN, action="read",
                       resource_type="session", occurred_at=NOW,
                       detail={"password": "s3cret", "nonsense": "ok"})
    record("mask A2.1 masked_detail['password'] 不為原值 's3cret'",
           e3.masked_detail.get("password") != "s3cret")
    record("mask A2.1 masked_detail 預設 default-deny 整欄遮罩",
           e3.masked_detail.get("password") == "[REDACTED]" or "password" not in e3.masked_detail)

    # ── 不同 scope 隔離 ─────────────────────────────────────────
    other_ten = "44444444-4444-4444-8444-444444444444"
    record("isolation A2.1 不同 tenant scope 回 None（首筆前）",
           repo.latest(installation_id=INST, tenant_id=other_ten) is None)
    o1 = append_action(repo, installation_id=INST, tenant_id=other_ten, action="login",
                       resource_type="session", occurred_at=NOW)
    record("isolation A2.1 不同 tenant 首筆 prev_hash None", o1.prev_hash is None)
    record("isolation A2.1 原 tenant latest 仍為 e3",
           repo.latest(installation_id=INST, tenant_id=TEN) is e3)

    # ── DENY ────────────────────────────────────────────────────
    expect_raises("deny A2.2 空 action 由 domain 擲 AuditValidationError", AuditValidationError,
                  lambda: append_action(repo, installation_id=INST, tenant_id=TEN, action="",
                                        resource_type="session", occurred_at=NOW))
    expect_raises("deny A2.2 非字串 action 由 domain 擲 AuditValidationError", AuditValidationError,
                  lambda: append_action(repo, installation_id=INST, tenant_id=TEN, action=123,  # type: ignore[arg-type]
                                        resource_type="session", occurred_at=NOW))
    expect_raises("deny A2.2 bytes 於 detail 由 domain 擲 AuditValidationError", AuditValidationError,
                  lambda: append_action(repo, installation_id=INST, tenant_id=TEN, action="read",
                                        resource_type="session", occurred_at=NOW,
                                        detail={"bin": b"\x00"}))
    expect_raises("deny A2.2 非 UUID tenant 由 domain 擲 AuditValidationError", AuditValidationError,
                  lambda: append_action(repo, installation_id=INST, tenant_id="not-a-uuid",
                                        action="read", resource_type="session", occurred_at=NOW))
    # 當 domain 擲錯時，repo 不應被「半污染」：latest 仍為 e3
    record("deny A2.2 domain 擲錯後 repo.latest 不變（仍是 e3）",
           repo.latest(installation_id=INST, tenant_id=TEN) is e3)

    # repo.append 本身對非 AuditEntry 擲錯（append-only + 類別性守衛）
    expect_raises("deny A2.2 repo.append 非 AuditEntry 擲 TypeError", TypeError,
                  lambda: repo.append({"fake": True}))  # type: ignore[arg-type]

    # ── DEPENDENCY（application 僅倚賴 ports / domain，不直接呼叫第三方）─────
    import inspect
    src = inspect.getsource(APP)
    record("dependency A2.3 application.py 不 import requests",
           "import requests" not in src and "from requests" not in src)
    record("dependency A2.3 application.py 不 import sqlalchemy",
           "import sqlalchemy" not in src and "from sqlalchemy" not in src)
    record("dependency A2.3 application.py 不 import psycopg",
           "import psycopg" not in src and "from psycopg" not in src)
    # application 只依 domain + ports
    record("dependency A2.3 application 僅 import domain + ports",
           "from .domain import" in src and "from .ports import" in src)

    # ── MUTATION（故意破壞 — 期望 domain 擲錯；verify_chain 守衛身分檢查）─────
    # 建一個 FakeEntry 繞 type() is AuditEntry 檢查 → verify_chain 擲 ENTRY_TYPE
    class FakeEntry:
        pass

    fake = FakeEntry()
    try:
        verify_chain([fake], expected_count=1, expected_tail_hash="a" * 64)
        record("mutation A2.4 verify_chain 拒非 AuditEntry（FakeEntry） [no-raise]", False)
    except Exception as e:  # noqa: BLE001
        is_chain_broken = type(e).__name__ == "AuditChainBroken"
        record(f"mutation A2.4 verify_chain 拒 FakeEntry [exc:{type(e).__name__}]", is_chain_broken)

    ok = all(r[1] for r in results)
    for name, passed in results:
        if not passed:
            print("FAIL:", name, flush=True)
    print(f"\n==== audit publisher wiring 總結 {sum(1 for x in results if x[1])}/{len(results)} PASS ====",
          flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
