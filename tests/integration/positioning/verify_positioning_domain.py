#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T08B positioning domain 承重（純 Python，無容器）：品質分數/band＋來源勝出＋build_estimate＋切換計畫。

承重重點（對齊契約 PositionEstimate、字典 §5.4）：
- score_observation [0,100]＝來源基礎權重 − 精度懲罰(min(acc,100)*0.5) − 新鮮度懲罰((age/max_age)*20)；clamp。
- band：stale（age>max_age）／excellent>=85／good>=70／fair>=50／poor。
- select_winner＝分數最高；其餘入 explanation.rejected。
- build_estimate：勝出來源之 lat/long 或室內欄位、estimated_at＝勝出觀測時間、source_observation_ids=[winner]、
  simulated＝勝出觀測 simulated、explanation 含 subscores/rejected/stale/switch_reason。
- estimate_position（application）：無 active profile→NoActiveProfile（缺省拒絕）；空觀測→NoUsableObservation；
  _to_candidate 驗證（extra/null/缺必填/simulated bool）。
- latest_switch_plan：翻舊＋設新＋每 asset 鎖＋單一交易需求（純決策）。
- MUTATION：壞版勝出（取最低分）使勝出來源改變，證明「取最高分」承重。

退出碼：全 PASS=0；任一 FAIL=1。
"""
import sys
from pathlib import Path

PLATFORM_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PLATFORM_ROOT))

from modules.positioning.domain import (  # noqa: E402
    QUALITY_BANDS,
    SOURCE_TYPES,
    CandidateObservation,
    NoUsableObservation,
    PositionEstimate,
    ValidationError,
    band_for,
    build_estimate,
    is_stale,
    latest_switch_plan,
    score_observation,
    select_winner,
)
from modules.positioning.application import (  # noqa: E402
    EstimateResult,
    NoActiveProfile,
    estimate_position,
)

NOW = "2026-10-15T08:00:00+00:00"
FRESH = "2026-10-15T08:00:00+00:00"       # age 0
HALF = "2026-10-15T07:57:30+00:00"        # age 150s（max_age 300 之半）
STALE = "2026-10-15T07:50:00+00:00"       # age 600s > 300 → stale
STALE_EQ = "2026-10-15T07:55:00+00:00"    # age 300s == max_age → 非 stale（嚴格 >）
ASSET = "a7000000-0000-0000-0000-0000000000a1"
SITE = "50000000-0000-0000-0000-0000000000a1"
PROF_ID = "70000000-0000-0000-0000-0000000000a1"
PROF = {"id": PROF_ID, "version": 3, "parameters": {}}   # 用 _DEFAULTS，帶 profile 追溯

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


def obs(oid, source="gps", observed=FRESH, simulated=False, **over):
    return CandidateObservation(id=oid, source_type=source, observed_at=observed, simulated=simulated, **over)


class FakeProfile:
    def __init__(self, profile=PROF):
        self.profile = profile
        self.calls = []

    def active_profile(self, site_id):
        self.calls.append(site_id)
        return self.profile


class NoProfile:
    def active_profile(self, site_id):
        return None


OID1 = "11111111-1111-1111-1111-111111111111"
OID2 = "22222222-2222-2222-2222-222222222222"
OID3 = "33333333-3333-3333-3333-333333333333"


def approx(a, b, tol=0.01):
    return abs(a - b) <= tol


def main():
    # ── score_observation 公式 ──
    record("score gps acc=10 fresh → 85（90-5-0）", approx(score_observation(obs(OID1, "gps", FRESH, accuracy_m=10), PROF, NOW), 85.0),
           str(score_observation(obs(OID1, "gps", FRESH, accuracy_m=10), PROF, NOW)))
    record("score gps acc=40 fresh → 70", approx(score_observation(obs(OID1, "gps", FRESH, accuracy_m=40), PROF, NOW), 70.0))
    record("score ble_rssi acc=None fresh → 50", approx(score_observation(obs(OID1, "ble_rssi", FRESH), PROF, NOW), 50.0))
    record("score manual acc=None fresh → 40", approx(score_observation(obs(OID1, "manual", FRESH), PROF, NOW), 40.0))
    record("score gps acc=0 age=150（半 max_age）→ 80（90-0-10）", approx(score_observation(obs(OID1, "gps", HALF, accuracy_m=0), PROF, NOW), 80.0),
           str(score_observation(obs(OID1, "gps", HALF, accuracy_m=0), PROF, NOW)))
    record("score 非列舉 source → ValidationError", raises(lambda: score_observation(obs(OID1, "laser", FRESH), PROF, NOW), ValidationError))

    # ── band ──
    record("band 85 → excellent", band_for(85.0, False, PROF) == "excellent")
    record("band 70 → good", band_for(70.0, False, PROF) == "good")
    record("band 50 → fair", band_for(50.0, False, PROF) == "fair")
    record("band 49 → poor", band_for(49.0, False, PROF) == "poor")
    record("band stale 旗標 → stale（不論分數）", band_for(99.0, True, PROF) == "stale")
    record("is_stale age>max_age → True", is_stale(obs(OID1, "gps", STALE), PROF, NOW) is True)
    record("is_stale fresh → False", is_stale(obs(OID1, "gps", FRESH), PROF, NOW) is False)

    # ── select_winner ──
    w, ws, rej = select_winner([obs(OID1, "gps", FRESH, accuracy_m=10), obs(OID2, "ble_rssi", FRESH)], PROF, NOW)
    record("select_winner 取最高分（gps 85 > ble_rssi 50）", w.id == OID1 and approx(ws, 85.0))
    record("select_winner rejected 含落選（ble_rssi）", len(rej) == 1 and rej[0]["id"] == OID2)
    record("select_winner 空 → NoUsableObservation", raises(lambda: select_winner([], PROF, NOW), NoUsableObservation))

    # ── build_estimate ──
    est = build_estimate(ASSET, [obs(OID1, "gps", FRESH, accuracy_m=10, latitude=25.0, longitude=121.5),
                                 obs(OID2, "ble_rssi", FRESH)], PROF, NOW)
    record("build_estimate → PositionEstimate、勝出 gps、band excellent", isinstance(est, PositionEstimate) and est.source_type == "gps" and est.quality_band == "excellent")
    record("build_estimate 戶外 lat/long 帶出", approx(est.latitude or -1, 25.0) and approx(est.longitude or -1, 121.5))
    record("build_estimate source_observation_ids=[winner]", est.source_observation_ids == [OID1])
    record("build_estimate estimated_at＝勝出觀測時間", est.estimated_at == FRESH)
    record("build_estimate explanation 含 winner/subscores/rejected/stale", set(est.explanation.keys()) >= {"winner", "subscores", "rejected", "stale", "switch_reason"})
    record("build_estimate simulated=False（勝出非模擬）", est.simulated is False)

    est_sim = build_estimate(ASSET, [obs(OID1, "gps", FRESH, accuracy_m=5, latitude=25.0, longitude=121.5, simulated=True)], PROF, NOW)
    record("build_estimate 勝出模擬 → simulated=True", est_sim.simulated is True)

    est_in = build_estimate(ASSET, [obs(OID1, "uwb_range", FRESH, accuracy_m=2, floor_id="f0000000-0000-0000-0000-0000000000a1", local_x=1.0, local_y=2.0)], PROF, NOW)
    record("build_estimate 室內（無 lat/long、有 floor_id/local）", est_in.latitude is None and est_in.floor_id == "f0000000-0000-0000-0000-0000000000a1" and approx(est_in.local_x or -1, 1.0))

    est_stale = build_estimate(ASSET, [obs(OID1, "gps", STALE, accuracy_m=0, latitude=25.0, longitude=121.5)], PROF, NOW)
    record("build_estimate 勝出過舊 → band stale", est_stale.quality_band == "stale")
    record("build_estimate 空觀測 → NoUsableObservation", raises(lambda: build_estimate(ASSET, [], PROF, NOW), NoUsableObservation))
    record("build_estimate 非 UUID asset → ValidationError", raises(lambda: build_estimate("nope", [obs(OID1, latitude=25.0, longitude=121.5)], PROF, NOW), ValidationError))
    record("build_estimate profile_id/version 追溯（0011 NN）", est.profile_id == PROF_ID and est.profile_version == 3)

    # ── 不變量（Codex R1 M2）──
    record("DENY accuracy 負 → ValidationError（否則負懲罰加分）", raises(lambda: build_estimate(ASSET, [obs(OID1, "gps", FRESH, accuracy_m=-5, latitude=25.0, longitude=121.5)], PROF, NOW), ValidationError))
    record("DENY latitude 越界 → ValidationError", raises(lambda: build_estimate(ASSET, [obs(OID1, "gps", FRESH, latitude=999.0, longitude=10.0)], PROF, NOW), ValidationError))
    record("DENY longitude 越界 → ValidationError", raises(lambda: build_estimate(ASSET, [obs(OID1, "gps", FRESH, latitude=25.0, longitude=999.0)], PROF, NOW), ValidationError))
    record("DENY lat 有 long 無（未成對）→ ValidationError", raises(lambda: build_estimate(ASSET, [obs(OID1, "gps", FRESH, latitude=25.0)], PROF, NOW), ValidationError))
    record("DENY 勝出觀測無可定位位置（純 ble_rssi 無座標）→ NoUsableObservation", raises(lambda: build_estimate(ASSET, [obs(OID1, "ble_rssi", FRESH)], PROF, NOW), NoUsableObservation))
    record("DENY 戶外勝出缺 accuracy_m → ValidationError（§5.4 戶外 accuracy 必填）", raises(lambda: build_estimate(ASSET, [obs(OID1, "gps", FRESH, latitude=25.0, longitude=121.5)], PROF, NOW), ValidationError))
    record("ALLOW 室內勝出免 accuracy（非戶外）", build_estimate(ASSET, [obs(OID1, "uwb_range", FRESH, floor_id="f0000000-0000-0000-0000-0000000000a1", local_x=1.0, local_y=2.0)], PROF, NOW).source_type == "uwb_range")
    record("DENY accuracy=NaN（build_estimate）→ ValidationError（非有限值）", raises(lambda: build_estimate(ASSET, [obs(OID1, "gps", FRESH, accuracy_m=float("nan"), latitude=25.0, longitude=121.5)], PROF, NOW), ValidationError))
    record("DENY accuracy=NaN（score_observation 直呼）→ ValidationError", raises(lambda: score_observation(obs(OID1, "gps", FRESH, accuracy_m=float("nan")), PROF, NOW), ValidationError))
    record("DENY accuracy 負（score_observation 直呼）→ ValidationError（計分入口自防）", raises(lambda: score_observation(obs(OID1, "gps", FRESH, accuracy_m=-5), PROF, NOW), ValidationError))
    record("DENY latitude=Infinity → ValidationError", raises(lambda: build_estimate(ASSET, [obs(OID1, "gps", FRESH, accuracy_m=5, latitude=float("inf"), longitude=10.0)], PROF, NOW), ValidationError))
    # profile fail-closed：缺 id/version → ValidationError（0011 NN）。
    record("DENY profile 缺 id → ValidationError（fail-closed）", raises(lambda: build_estimate(ASSET, [obs(OID1, "gps", FRESH, accuracy_m=5, latitude=25.0, longitude=121.5)], {"parameters": {}, "version": 1}, NOW), ValidationError))
    record("DENY profile 缺 version → ValidationError（fail-closed）", raises(lambda: build_estimate(ASSET, [obs(OID1, "gps", FRESH, accuracy_m=5, latitude=25.0, longitude=121.5)], {"id": PROF_ID, "parameters": {}}, NOW), ValidationError))
    record("ALLOW 非勝出之無位置觀測仍可為候選（gps 勝出）", build_estimate(ASSET, [obs(OID1, "gps", FRESH, accuracy_m=5, latitude=25.0, longitude=121.5), obs(OID2, "ble_rssi", FRESH)], PROF, NOW).source_type == "gps")

    # ── 邊界（Codex R1 m1）──
    record("score clamp 下界：負分 clamp 到 0（simulator acc=100 age>0）", score_observation(obs(OID1, "simulator", HALF, accuracy_m=100), PROF, NOW) == max(0.0, 30 - 50 - 10))
    record("score accuracy cap 100（acc=200 與 100 懲罰相同）",
           score_observation(obs(OID1, "gps", FRESH, accuracy_m=200), PROF, NOW) == score_observation(obs(OID1, "gps", FRESH, accuracy_m=100), PROF, NOW))
    record("age==max_age 不算 stale（嚴格 >）", is_stale(obs(OID1, "gps", STALE_EQ), PROF, NOW) is False)
    record("profile 門檻覆寫：band_good=95 時 score 85 → fair", band_for(85.0, False, {"parameters": {"band_good": 95.0, "band_excellent": 96.0}}) == "fair")
    record("source_base 覆寫：profile 指定 ble_rssi=95 → score 95", approx(score_observation(obs(OID1, "ble_rssi", FRESH), {"parameters": {"source_base": {"ble_rssi": 95.0}}}, NOW), 95.0))
    # 並列取先出現：兩筆同分 gps，先出現者勝。
    w2, _, _ = select_winner([obs(OID1, "gps", FRESH, accuracy_m=10, latitude=25.0, longitude=121.5), obs(OID2, "gps", FRESH, accuracy_m=10, latitude=26.0, longitude=120.0)], PROF, NOW)
    record("select_winner 並列同分取先出現者", w2.id == OID1)

    # ── application.estimate_position ──
    body = [{"id": OID1, "source_type": "gps", "observed_at": FRESH, "accuracy_m": 10, "latitude": 25.0, "longitude": 121.5},
            {"id": OID2, "source_type": "ble_rssi", "observed_at": FRESH}]
    fp = FakeProfile()
    r = estimate_position(fp, ASSET, SITE, body, NOW)
    record("estimate_position → EstimateResult、勝出 gps、呼叫 profile port", isinstance(r, EstimateResult) and r.estimate.source_type == "gps" and fp.calls == [SITE])
    record("estimate_position 回 switch_plan（翻舊＋設新＋鎖＋單一交易）",
           r.switch_plan["requires_lock"] is True and r.switch_plan["must_be_single_transaction"] is True and r.switch_plan["promote"]["estimate_id"] == r.estimate.id)
    record("estimate_position 無 active profile → NoActiveProfile（缺省拒絕）", raises(lambda: estimate_position(NoProfile(), ASSET, SITE, body, NOW), NoActiveProfile))
    record("estimate_position 空觀測 → NoUsableObservation", raises(lambda: estimate_position(fp, ASSET, SITE, [], NOW), NoUsableObservation))
    record("estimate_position 非 UUID site → ValidationError", raises(lambda: estimate_position(fp, ASSET, "nope", body, NOW), ValidationError))
    record("_to_candidate extra 欄位 → ValidationError", raises(lambda: estimate_position(fp, ASSET, SITE, [dict(body[0], evil=1)], NOW), ValidationError))
    record("_to_candidate 顯式 null → ValidationError", raises(lambda: estimate_position(fp, ASSET, SITE, [dict(body[0], accuracy_m=None)], NOW), ValidationError))
    record("_to_candidate 缺必填 → ValidationError", raises(lambda: estimate_position(fp, ASSET, SITE, [{"id": OID1, "source_type": "gps"}], NOW), ValidationError))
    record("_to_candidate simulated 非 bool → ValidationError", raises(lambda: estimate_position(fp, ASSET, SITE, [dict(body[0], simulated="yes")], NOW), ValidationError))

    # ── latest_switch_plan ──
    plan = latest_switch_plan(ASSET, OID1)
    record("latest_switch_plan 結構（demote/promote/requires_lock/single_transaction）",
           plan["demote"]["set_is_latest"] is False and plan["promote"]["estimate_id"] == OID1 and plan["requires_lock"] is True and plan["must_be_single_transaction"] is True)
    record("latest_switch_plan 非 UUID → ValidationError", raises(lambda: latest_switch_plan("nope", OID1), ValidationError))

    # ── 列舉完整性 ──
    record("列舉：SOURCE_TYPES 7／QUALITY_BANDS 5", len(SOURCE_TYPES) == 7 and len(QUALITY_BANDS) == 5)

    # ── MUTATION：壞版勝出取最低分 → 勝出來源改變（證明取最高分承重）──
    cands = [obs(OID1, "gps", FRESH, accuracy_m=10), obs(OID2, "manual", FRESH)]
    scored = [(o, score_observation(o, PROF, NOW)) for o in cands]
    broken_winner = min(scored, key=lambda t: t[1])[0]   # 壞版：取最低分
    real_winner, _, _ = select_winner(cands, PROF, NOW)  # 正式：取最高分
    record("MUTATION：壞版（取最低分）勝出＝manual，與正式（gps）不同（證取最高分承重）",
           broken_winner.id == OID2 and real_winner.id == OID1)
    record("MUTATION 對照：正式版勝出確為最高分 gps", real_winner.source_type == "gps")

    ok = all(r[1] for r in results)
    print("\n==== 總結 %d/%d PASS ====" % (sum(1 for r in results if r[1]), len(results)), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
