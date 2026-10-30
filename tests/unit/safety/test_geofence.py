#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-GEOFENCE-DWELL-EVENTS domain 狀態機純函式承重（無 DB；assert-based、exit 0/1）。

涵蓋：進入去抖動（entry_dwell 前不確認）、離開去抖動（exit_dwell）、移轉（exit 舊+enter 新）、
久待 dwell（達 stay_too_long 一次、不重複）、stay None 不產 dwell、flapping 不誤轉、驗證（非 UUID/naive 時間/壞參數）。
純標準庫。
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

for _s in ("stdout", "stderr"):
    try:
        getattr(sys, _s).reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

PLATFORM_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PLATFORM_ROOT))

from modules.safety.geofence import (  # noqa: E402
    GeofenceParams, GeofenceState, ValidationError, evaluate_geofence,
)

Z1 = "21000000-0000-0000-0000-0000000000a1"
Z2 = "21000000-0000-0000-0000-0000000000a2"
T0 = datetime(2026, 10, 30, 10, 0, 0, tzinfo=timezone.utc)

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


def types(evs):
    return [e["event_type"] for e in evs]


def main():
    P = GeofenceParams(entry_dwell_sec=5, exit_dwell_sec=10, stay_too_long_sec=60)

    # ── 進入去抖動：candidate 未滿 entry_dwell 不確認；滿了才 enter ──
    evs, s = evaluate_geofence(GeofenceState(), Z1, T0, P)
    record("enter 去抖動：首見不立即 enter", types(evs) == [] and s.candidate_zone_id == Z1
           and s.confirmed_zone_id is None)
    evs, s = evaluate_geofence(s, Z1, T0 + timedelta(seconds=3), P)
    record("enter 去抖動：3s(<5) 仍不 enter", types(evs) == [])
    evs, s = evaluate_geofence(s, Z1, T0 + timedelta(seconds=5), P)
    record("enter 去抖動：5s(>=5) → geofence_enter Z1", types(evs) == ["geofence_enter"]
           and evs[0]["zone_id"] == Z1 and s.confirmed_zone_id == Z1)
    t_conf = T0 + timedelta(seconds=5)

    # ── 久待：達 stay_too_long 發一次、再觀測不重複 ──
    evs, s = evaluate_geofence(s, Z1, t_conf + timedelta(seconds=30), P)
    record("dwell：30s(<60) 未達久待", types(evs) == [])
    evs, s = evaluate_geofence(s, Z1, t_conf + timedelta(seconds=60), P)
    record("dwell：60s(>=60) → dwell Z1 一次", types(evs) == ["dwell"] and evs[0]["zone_id"] == Z1
           and s.dwell_emitted is True)
    evs, s = evaluate_geofence(s, Z1, t_conf + timedelta(seconds=120), P)
    record("dwell：不重複發第二次", types(evs) == [])

    # ── 離開去抖動：觀測 None，滿 exit_dwell 才 exit ──
    evs, s = evaluate_geofence(s, None, t_conf + timedelta(seconds=130), P)
    record("exit 去抖動：剛離開(<10s) 不 exit", types(evs) == [] and s.confirmed_zone_id == Z1)
    evs, s = evaluate_geofence(s, None, t_conf + timedelta(seconds=141), P)
    record("exit 去抖動：>=10s → geofence_exit Z1、confirmed 清空", types(evs) == ["geofence_exit"]
           and evs[0]["zone_id"] == Z1 and s.confirmed_zone_id is None)

    # ── 移轉 Z1→Z2：需同時滿足 entry(5)＋exit(10) 去抖動＝max=10s 才確認（Codex Major：exit debounce 不可被繞過）──
    _, s2 = evaluate_geofence(GeofenceState(), Z1, T0, P)
    _, s2 = evaluate_geofence(s2, Z1, T0 + timedelta(seconds=5), P)  # confirmed Z1（enter-from-None 用 entry=5）
    evs, s2 = evaluate_geofence(s2, Z2, T0 + timedelta(seconds=6), P)   # candidate Z2
    record("移轉：候選 Z2 未滿去抖動不轉", types(evs) == [] and s2.confirmed_zone_id == Z1)
    evs, s2 = evaluate_geofence(s2, Z2, T0 + timedelta(seconds=11), P)  # 候選 5s（<max(5,10)=10）
    record("移轉：僅達 entry_dwell(5)、未達 exit_dwell(10) → 尚不轉（exit debounce 被尊重）",
           types(evs) == [] and s2.confirmed_zone_id == Z1)
    evs, s2 = evaluate_geofence(s2, Z2, T0 + timedelta(seconds=16), P)  # 候選 10s（>=max）
    record("移轉：達 max(entry,exit)=10s → exit Z1 + enter Z2（順序）",
           types(evs) == ["geofence_exit", "geofence_enter"]
           and evs[0]["zone_id"] == Z1 and evs[1]["zone_id"] == Z2 and s2.confirmed_zone_id == Z2)

    # ── flapping：候選短暫跳走又跳回，不誤轉 ──
    _, s3 = evaluate_geofence(GeofenceState(), Z1, T0, P)
    _, s3 = evaluate_geofence(s3, Z1, T0 + timedelta(seconds=5), P)  # confirmed Z1
    evs, s3 = evaluate_geofence(s3, Z2, T0 + timedelta(seconds=6), P)  # 跳 Z2
    evs, s3 = evaluate_geofence(s3, Z1, T0 + timedelta(seconds=7), P)  # 跳回 Z1（<entry_dwell）
    record("flapping：短暫跳走又回 → 不產事件、confirmed 仍 Z1",
           types(evs) == [] and s3.confirmed_zone_id == Z1 and s3.candidate_zone_id == Z1)

    # ── stay_too_long None → 不產 dwell ──
    PN = GeofenceParams(entry_dwell_sec=5, exit_dwell_sec=10, stay_too_long_sec=None)
    _, s4 = evaluate_geofence(GeofenceState(), Z1, T0, PN)
    _, s4 = evaluate_geofence(s4, Z1, T0 + timedelta(seconds=5), PN)
    evs, s4 = evaluate_geofence(s4, Z1, T0 + timedelta(seconds=9999), PN)
    record("stay None：永不產 dwell", types(evs) == [])

    # ── 驗證 ──
    expect_raises("deny observed 非 UUID → ValidationError", ValidationError,
                  lambda: evaluate_geofence(GeofenceState(), "not-a-uuid", T0, P))
    expect_raises("deny now 無時區（naive）→ ValidationError", ValidationError,
                  lambda: evaluate_geofence(GeofenceState(), Z1, datetime(2026, 10, 30, 10, 0, 0), P))
    expect_raises("deny entry_dwell 負數 → ValidationError", ValidationError,
                  lambda: GeofenceParams(entry_dwell_sec=-1))
    expect_raises("deny stay_too_long<=0 → ValidationError", ValidationError,
                  lambda: GeofenceParams(stay_too_long_sec=0))
    expect_raises("deny entry_dwell NaN → ValidationError", ValidationError,
                  lambda: GeofenceParams(entry_dwell_sec=float("nan")))
    expect_raises("deny exit_dwell inf → ValidationError", ValidationError,
                  lambda: GeofenceParams(exit_dwell_sec=float("inf")))
    # 倒退時間（亂序定位）拒絕。
    _, sb = evaluate_geofence(GeofenceState(), Z1, T0 + timedelta(seconds=100), P)
    expect_raises("deny now 早於既有狀態時刻 → ValidationError", ValidationError,
                  lambda: evaluate_geofence(sb, Z1, T0 + timedelta(seconds=50), P))

    ok = all(r[1] for r in results)
    print("\n==== 總結 %d/%d PASS ====" % (sum(1 for x in results if x[1]), len(results)), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
