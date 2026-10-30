#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-DISPATCH-EVENTS domain 純偵測＋FHIR 碼映射承重（無 DB；assert-based、exit 0/1）。

涵蓋：狀態轉移發事件（進入即發、同狀態不發、首見發）、驗證（列舉/naive 時間）、
FHIR egress 碼映射（dispatch-available/assigned/off-site、subject opaque、severity）。純標準庫。
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

for _s in ("stdout", "stderr"):
    try:
        getattr(sys, _s).reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

PLATFORM_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PLATFORM_ROOT))

from modules.safety.dispatch import (  # noqa: E402
    DISPATCH_EVENT_TYPES, PURPOSE_DISPATCH_SAFETY, ValidationError, evaluate_dispatch,
)
from modules.integration.fhir_flag import (  # noqa: E402
    PURPOSE_DISPATCH_SAFETY, PurposeViolation, map_event_to_flag, validate_flag,
)

ASSET = "a9000000-0000-0000-0000-0000000000a1"
AT = datetime(2026, 10, 30, 10, 0, 0, tzinfo=timezone.utc)
ATS = "2026-10-30T10:00:00+00:00"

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


def et(evs):
    return [e["event_type"] for e in evs]


def main():
    # 首見→available：發 dispatch_available。
    evs, st = evaluate_dispatch(None, "available", AT)
    record("首見 None→available → dispatch_available", et(evs) == ["dispatch_available"] and st == "available"
           and evs[0]["purpose"] == PURPOSE_DISPATCH_SAFETY)
    # available→assigned：發 dispatch_assigned。
    evs, st = evaluate_dispatch("available", "assigned", AT)
    record("available→assigned → dispatch_assigned", et(evs) == ["dispatch_assigned"] and st == "assigned")
    # 同狀態不發。
    evs, st = evaluate_dispatch("assigned", "assigned", AT)
    record("assigned→assigned（同）→ 不發", et(evs) == [])
    # assigned→off_site：發 off_site。
    evs, st = evaluate_dispatch("assigned", "off_site", AT)
    record("assigned→off_site → off_site", et(evs) == ["off_site"])
    # 驗證。
    expect_raises("deny new_status 非列舉 → ValidationError", ValidationError,
                  lambda: evaluate_dispatch(None, "bogus", AT))
    expect_raises("deny prev_status 非列舉 → ValidationError", ValidationError,
                  lambda: evaluate_dispatch("weird", "available", AT))
    expect_raises("deny now naive → ValidationError", ValidationError,
                  lambda: evaluate_dispatch(None, "available", datetime(2026, 10, 30, 10, 0, 0)))
    record("DISPATCH_EVENT_TYPES = dispatch_available/assigned/off_site",
           set(DISPATCH_EVENT_TYPES) == {"dispatch_available", "dispatch_assigned", "off_site"})

    # ── FHIR egress 碼映射（dispatch → 權威碼、subject opaque、purpose 紅線閘）──
    flag = map_event_to_flag({"event_type": "dispatch_assigned", "subject_ref": ASSET,
                              "floor_id": "41000000-0000-0000-0000-0000000000a1", "occurred_at": ATS,
                              "purpose": PURPOSE_DISPATCH_SAFETY})
    record("FHIR：dispatch_assigned(dispatch_safety) → code dispatch-assigned(info)",
           flag["code"]["coding"][0]["code"] == "dispatch-assigned"
           and any(e["url"].endswith("flag-severity") and e["valueString"] == "info"
                   for e in flag["extension"])
           and validate_flag(flag) == [])
    flag2 = map_event_to_flag({"event_type": "off_site", "subject_ref": ASSET, "occurred_at": ATS,
                               "purpose": PURPOSE_DISPATCH_SAFETY})
    record("FHIR：off_site → code off-site(warning)、subject opaque、validator 綠",
           flag2["code"]["coding"][0]["code"] == "off-site"
           and flag2["subject"]["identifier"]["value"] == ASSET and validate_flag(flag2) == [])
    # 用途紅線閘：dispatch 事件缺 purpose 或常態追蹤用途 → PurposeViolation（Codex Major）。
    expect_raises("FHIR 用途紅線：dispatch 缺 purpose → PurposeViolation", PurposeViolation,
                  lambda: map_event_to_flag({"event_type": "dispatch_assigned", "subject_ref": ASSET, "occurred_at": ATS}))
    expect_raises("FHIR 用途紅線：routine_employee_tracking → PurposeViolation", PurposeViolation,
                  lambda: map_event_to_flag({"event_type": "dispatch_assigned", "subject_ref": ASSET,
                                             "occurred_at": ATS, "purpose": "routine_employee_tracking"}))

    ok = all(r[1] for r in results)
    print("\n==== 總結 %d/%d PASS ====" % (sum(1 for x in results if x[1]), len(results)), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
