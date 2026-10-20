#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T06B bindings application 承重（純 Python，假 repo，無容器）。

承重：
- create_binding：以注入金鑰算識別碼雜湊→repo 解析 device→規則→寫入；
  * 解析不到 → IdentifierNotResolvable（缺省拒絕）；
  * primary_tag 應用層前置（has_active_primary_tag）命中 → BindingConflict；
  * 前置漏判但 DB partial unique 兜底（repo.create_binding 拋 BindingConflict）→ 仍 BindingConflict（承重）；
  * 非 primary_tag 角色不受前置約束（has_primary=True 仍可建 tracker）；
  * 金鑰缺失 → ValidationError（金鑰注入、不內嵌）。
- terminate_binding：原子條件寫入；updated→回；conflict（已解綁）→StatusConflict；
  not_found→BindingNotFound；未知 outcome→RuntimeError（fail-closed）。

退出碼：全 PASS=0；任一 FAIL=1。
"""
import sys
from pathlib import Path

PLATFORM_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PLATFORM_ROOT))

from modules.bindings.application import (  # noqa: E402
    create_binding,
    terminate_binding,
)
from modules.bindings.domain import (  # noqa: E402
    Binding,
    BindingConflict,
    BindingNotFound,
    IdentifierNotResolvable,
    StatusConflict,
    ValidationError,
)

KEY = b"t06b-app-test-hmac-key-0123456789"
DEV = "d6000000-0000-0000-0000-0000000000a1"
ASSET = "a7000000-0000-0000-0000-0000000000a1"
BINDING_ID = "b8000000-0000-0000-0000-0000000000a1"

GOOD = {"asset_id": ASSET, "identifier_type": "ble_mac",
        "identifier_value": "aa:bb:cc:00:11:22", "binding_role": "primary_tag", "bind_method": "manual"}

results = []


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (" :: " + detail) if detail else ""), flush=True)


def raises(fn, exc):
    try:
        fn()
        return False
    except exc:
        return True
    except Exception:
        return False


def mk_binding(role="primary_tag", valid_until=None):
    return Binding(id=BINDING_ID, asset_id=ASSET, device_id=DEV, binding_role=role,
                   valid_from="2026-01-01T00:00:00+08:00", valid_until=valid_until, bind_method="manual")


class FakeRepo:
    def __init__(self, *, resolve_device=DEV, has_primary=False, create_conflict=False,
                 terminate_outcome="updated", binding=None):
        self._resolve = resolve_device
        self._has_primary = has_primary
        self._create_conflict = create_conflict
        self._terminate_outcome = terminate_outcome
        self._binding = binding
        self.created = None

    def resolve_device_id_by_identifier(self, lookup_hash, identifier_type):
        return self._resolve

    def has_active_primary_tag(self, device_id):
        return self._has_primary

    def create_binding(self, device_id, data):
        if self._create_conflict:
            raise BindingConflict()
        self.created = (device_id, data)
        return mk_binding(role=data.binding_role)

    def get_binding(self, binding_id):
        return self._binding

    def terminate_binding(self, binding_id, valid_until):
        if self._terminate_outcome == "updated":
            return ("updated", mk_binding(valid_until=valid_until))
        return (self._terminate_outcome, None)

    def list_bindings_for_asset(self, asset_id):
        return []


def main():
    # ALLOW：resolve→device→建 primary_tag。
    repo = FakeRepo()
    b = create_binding(repo, KEY, GOOD)
    record("ALLOW create primary_tag（resolve→device→寫入）", isinstance(b, Binding) and b.device_id == DEV and repo.created is not None)

    # 識別碼無法解析 → IdentifierNotResolvable。
    record("識別碼解析不到（repo 回 None）→ IdentifierNotResolvable",
           raises(lambda: create_binding(FakeRepo(resolve_device=None), KEY, GOOD), IdentifierNotResolvable))

    # primary_tag 應用層前置命中 → BindingConflict。
    record("primary_tag 應用層前置（has_active_primary_tag=True）→ BindingConflict",
           raises(lambda: create_binding(FakeRepo(has_primary=True), KEY, GOOD), BindingConflict))

    # 前置漏判、DB partial unique 兜底（repo.create_binding 拋 BindingConflict）→ 仍 BindingConflict（承重）。
    record("DB partial unique 兜底（前置過、create 拋 BindingConflict）→ 仍 BindingConflict",
           raises(lambda: create_binding(FakeRepo(has_primary=False, create_conflict=True), KEY, GOOD), BindingConflict))

    # 非 primary_tag 不受前置約束：has_primary=True 仍可建 tracker。
    repo_tr = FakeRepo(has_primary=True)
    bt = create_binding(repo_tr, KEY, dict(GOOD, binding_role="tracker"))
    record("非 primary_tag（tracker）不受『一機一 primary』前置約束 → 可建",
           isinstance(bt, Binding) and bt.binding_role == "tracker")

    # 金鑰缺失 → ValidationError（金鑰注入、不內嵌）。
    record("金鑰缺失（空 bytes）→ ValidationError", raises(lambda: create_binding(FakeRepo(), b"", GOOD), ValidationError))

    # 結構錯 → ValidationError。
    record("create body 多餘欄位 → ValidationError", raises(lambda: create_binding(FakeRepo(), KEY, dict(GOOD, evil=1)), ValidationError))

    # terminate：updated → 回帶 valid_until 的 binding。
    tb = terminate_binding(FakeRepo(terminate_outcome="updated"), BINDING_ID, "2026-07-01T00:00:00+08:00")
    record("terminate updated → 回帶 valid_until 的 binding", isinstance(tb, Binding) and tb.valid_until == "2026-07-01T00:00:00+08:00")

    # terminate conflict（已解綁）→ StatusConflict。
    record("terminate 並發已解綁（conflict）→ StatusConflict",
           raises(lambda: terminate_binding(FakeRepo(terminate_outcome="conflict"), BINDING_ID, "2026-07-01T00:00:00+08:00"), StatusConflict))

    # terminate not_found → BindingNotFound。
    record("terminate 不可見（not_found）→ BindingNotFound",
           raises(lambda: terminate_binding(FakeRepo(terminate_outcome="not_found"), BINDING_ID, "2026-07-01T00:00:00+08:00"), BindingNotFound))

    # terminate 未知 outcome → RuntimeError（fail-closed）。
    record("terminate 未知 outcome → RuntimeError（fail-closed、不視為成功）",
           raises(lambda: terminate_binding(FakeRepo(terminate_outcome="weird"), BINDING_ID, "2026-07-01T00:00:00+08:00"), RuntimeError))

    # terminate 非 UUID → BindingNotFound；valid_until 空 → ValidationError。
    record("terminate 非 UUID binding_id → BindingNotFound",
           raises(lambda: terminate_binding(FakeRepo(), "notuuid", "2026-07-01T00:00:00+08:00"), BindingNotFound))
    record("terminate valid_until 空字串 → ValidationError",
           raises(lambda: terminate_binding(FakeRepo(), BINDING_ID, ""), ValidationError))
    record("terminate valid_until 非法時間格式（'not-a-timestamp'）→ ValidationError（不交給 repo）",
           raises(lambda: terminate_binding(FakeRepo(), BINDING_ID, "not-a-timestamp"), ValidationError))

    ok = all(r[1] for r in results)
    print("\n==== 總結 %d/%d PASS ====" % (sum(1 for r in results if r[1]), len(results)), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
