#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T05C domain 承重（純 Python 單元級，無容器）：能力缺省停用 ＋ 狀態機轉移。

鐵則（意圖卡）：capability 不由型號猜；缺省＝停用。
  只有 device_capabilities 顯式 status='verified' 且 valid_to IS NULL 才算「啟用」；
  unknown/reported/disabled/無列/已失效（valid_to 非 None）＝停用（安全推論）。
正式函式 resolve_effective_capabilities 不提供任何放寬缺省的開關。

承重證明（mutation）：以本地「故意改壞（缺省啟用）」的替代解析，證明它會違反正式函式所滿足的
『未驗證→空集』斷言＝該缺省停用是承重判斷；若缺省被改壞，正常斷言即轉紅。

狀態機承重：合法轉移放行、非法轉移/原地自轉/非法狀態一律 InvalidStatusTransition。

退出碼：全 PASS=0；任一 FAIL=1（fail-closed）。
"""
import sys
from pathlib import Path

PLATFORM_ROOT = Path(__file__).resolve().parents[3]  # platform/
sys.path.insert(0, str(PLATFORM_ROOT))

from modules.devices.domain import (  # noqa: E402
    CapabilityRecord,
    InvalidStatusTransition,
    resolve_effective_capabilities,
    validate_status_transition,
)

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


def main():
    # ── 能力缺省停用 ──────────────────────────────────────────
    rows_disabled = [
        CapabilityRecord("sensor.temp", "unknown", None),
        CapabilityRecord("input.sos", "reported", None),
        CapabilityRecord("motion.accel", "disabled", None),
        CapabilityRecord("gps.fix", "verified", "2026-01-01T00:00:00+00:00"),  # 已失效（valid_to 非 None）
    ]
    real_disabled = resolve_effective_capabilities(rows_disabled)
    record("缺省停用：無任何有效 verified → 有效能力集為空", real_disabled == set(), "eff=%r" % sorted(real_disabled))

    rows_mixed = [
        CapabilityRecord("input.sos", "verified", None),
        CapabilityRecord("sensor.temp", "reported", None),
    ]
    eff2 = resolve_effective_capabilities(rows_mixed)
    record("顯式 verified+valid → 啟用", "input.sos" in eff2, "eff=%r" % sorted(eff2))
    record("同裝置未驗證能力仍停用", "sensor.temp" not in eff2, "eff=%r" % sorted(eff2))
    record("無能力列 → 全停用", resolve_effective_capabilities([]) == set(), "")

    # MUTATION 承重：本地「故意改壞＝缺省啟用」替代解析，證明它違反正式函式所滿足的『未驗證→空集』斷言。
    #   正式函式 real_disabled==set()（斷言成立）；改壞版 != set()（斷言轉紅）→ 證缺省停用承重。
    def _mutated_default_enabled(records):
        return {r.capability_code for r in records}  # 故意 bug：不看 verified，一律啟用

    mutated = _mutated_default_enabled(rows_disabled)
    record("MUTATION 缺省停用承重：改壞成『缺省啟用』會讓『未驗證→空集』斷言轉紅（正式函式滿足、改壞版違反）",
           real_disabled == set() and mutated != set() and len(mutated) == 4,
           "real=%r mutated=%r" % (sorted(real_disabled), sorted(mutated)))

    # ── 狀態機轉移承重 ────────────────────────────────────────
    record("合法轉移 provisioning→active 放行", validate_status_transition("provisioning", "active") == "active")
    record("合法轉移 active→offline 放行", validate_status_transition("active", "offline") == "offline")
    record("合法轉移 active→revoked 放行", validate_status_transition("active", "revoked") == "revoked")
    record("合法轉移 any→retired 放行（active→retired）", validate_status_transition("active", "retired") == "retired")
    record("非法轉移 retired→active 被擋（終態）",
           raises(lambda: validate_status_transition("retired", "active"), InvalidStatusTransition))
    record("非法轉移 revoked→active 被擋（revoked 只能進 retired）",
           raises(lambda: validate_status_transition("revoked", "active"), InvalidStatusTransition))
    record("原地自轉 active→active 被擋（需實際變更）",
           raises(lambda: validate_status_transition("active", "active"), InvalidStatusTransition))
    record("非法目標狀態 active→bogus 被擋",
           raises(lambda: validate_status_transition("active", "bogus"), InvalidStatusTransition))
    record("非法目前狀態 bogus→active 被擋",
           raises(lambda: validate_status_transition("bogus", "active"), InvalidStatusTransition))

    ok = all(r[1] for r in results)
    print("\n==== 總結 %d/%d PASS ====" % (sum(1 for r in results if r[1]), len(results)), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
