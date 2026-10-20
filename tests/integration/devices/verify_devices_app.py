#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T05C application 層承重（純 Python，假 repo，無容器）：狀態轉移用例＋原子性。

承重（Codex R2 Major：狀態轉移須原子，避免並發下依過期狀態寫出非法轉移）：
- transition_device_status 讀取現狀→驗轉移→以「帶 expected_status 的條件寫入」交給 repo；
- repo 回 (outcome, device)：outcome ∈ {'updated','conflict','not_found'}；
- 若底層狀態在讀取後被並發改掉（expected_status 不符）→ repo 回 'conflict' → 應用層升 StatusConflict，
  絕不把目前狀態不允許的轉移寫進去。
另驗：合法轉移套用、非法轉移於寫入前被擋、裝置不存在、非法目標狀態。

退出碼：全 PASS=0；任一 FAIL=1。
"""
import sys
from dataclasses import replace
from pathlib import Path

PLATFORM_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PLATFORM_ROOT))

from modules.devices.application import transition_device_status  # noqa: E402
from modules.devices.domain import (  # noqa: E402
    Device,
    DeviceNotFound,
    InvalidStatusTransition,
    StatusConflict,
    ValidationError,
)

DEV_ID = "d7000000-0000-0000-0000-0000000000a1"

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


def mk_device(status):
    return Device(id=DEV_ID, site_id="50000000-0000-0000-0000-0000000000a1",
                  device_code="SN-A", device_type="simulator", status=status,
                  hardware_model=None, hardware_rev=None, firmware_version=None,
                  identity_key_id=None, row_version=1)


class FakeRepo:
    """假 repo：get_device 回建構時的 device；update_device_status 做『帶 expected_status 的
    條件寫入』——可用 concurrent_status 模擬讀取後底層被並發改掉（→ expected 不符 → conflict）。"""

    def __init__(self, dev, *, concurrent_status=None, update_not_found=False):
        self._dev = dev
        self._concurrent = concurrent_status  # None=未並發變更
        self._update_not_found = update_not_found  # 模擬讀取後、update 階段才被刪除

    def get_device(self, device_id):
        return self._dev

    def update_device_status(self, device_id, expected_status, new_status):
        if self._update_not_found or self._dev is None:
            return ("not_found", None)  # 讀取後被刪除→條件寫入階段找不到
        current = self._concurrent if self._concurrent is not None else self._dev.status
        if current != expected_status:
            return ("conflict", None)  # 並發改過→條件不符→不寫
        return ("updated", replace(self._dev, status=new_status, row_version=self._dev.row_version + 1))


def main():
    # 合法轉移套用
    repo = FakeRepo(mk_device("active"))
    dev = transition_device_status(repo, DEV_ID, "offline")
    record("合法轉移 active→offline 套用（row_version+1）", dev.status == "offline" and dev.row_version == 2,
           "status=%s rv=%d" % (dev.status, dev.row_version))

    # 原子承重：讀到 active（允許→offline），但底層已被並發改成 retired → 條件寫入 conflict → StatusConflict
    repo_conc = FakeRepo(mk_device("active"), concurrent_status="retired")
    record("原子承重：讀後並發改為 retired → 條件寫入衝突 → StatusConflict（不寫出非法轉移）",
           raises(lambda: transition_device_status(repo_conc, DEV_ID, "offline"), StatusConflict))

    # 非法轉移於寫入前被擋（retired 終態）
    repo_ret = FakeRepo(mk_device("retired"))
    record("非法轉移 retired→active 於寫入前被擋（InvalidStatusTransition）",
           raises(lambda: transition_device_status(repo_ret, DEV_ID, "active"), InvalidStatusTransition))

    # 原地自轉被擋
    record("原地自轉 active→active 被擋",
           raises(lambda: transition_device_status(FakeRepo(mk_device("active")), DEV_ID, "active"),
                  InvalidStatusTransition))

    # 非法目標狀態
    record("非法目標狀態 → ValidationError",
           raises(lambda: transition_device_status(FakeRepo(mk_device("active")), DEV_ID, "bogus"), ValidationError))

    # 裝置不存在（首次讀取即 None）
    record("裝置不存在（首次讀取 None）→ DeviceNotFound",
           raises(lambda: transition_device_status(FakeRepo(None), DEV_ID, "offline"), DeviceNotFound))

    # 讀取後、update 階段才被刪除（repo 回 not_found）→ DeviceNotFound（fail-closed）
    record("讀後被刪、update 階段回 not_found → DeviceNotFound（fail-closed）",
           raises(lambda: transition_device_status(FakeRepo(mk_device("active"), update_not_found=True), DEV_ID, "offline"),
                  DeviceNotFound))

    ok = all(r[1] for r in results)
    print("\n==== 總結 %d/%d PASS ====" % (sum(1 for r in results if r[1]), len(results)), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
