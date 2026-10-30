#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-FHIR-EGRESS-GATEWAY domain/application 純函式承重（無 DB；assert-based、exit 0/1）。

涵蓋：事件→Flag 映射（長照權威碼、status=active、category=safety、subject opaque 分 system、severity＋floor/zone extension）、
去敏/遮罩閘（頂層＋**巢狀** PII、external_ref 真名/非 opaque、輸出無禁用鍵）、**嚴格** validator 抓假綠、
consent gate（fail-closed）、MappingUnavailable（含 geofence_enter/dwell 缺碼不捏）、ValidationError。純標準庫。
"""
import sys
from pathlib import Path

for _s in ("stdout", "stderr"):
    try:
        getattr(sys, _s).reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

PLATFORM_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PLATFORM_ROOT))

from modules.integration.fhir_flag import (  # noqa: E402
    ASSET_REF_SYSTEM, CATEGORY_SYSTEM, EVENT_CODE_MAP, EXTERNAL_REF_SYSTEM, LTC_CODE_SYSTEM,
    SEVERITY_EXT_URL, MappingUnavailable, PiiLeakBlocked, ValidationError, map_event_to_flag, validate_flag,
)
from modules.integration.application import produce_safety_flag  # noqa: E402
from modules.integration.api import ConsentRequired, problem_for  # noqa: E402

ASSET = "a9000000-0000-0000-0000-0000000000a1"
FLOOR = "41000000-0000-0000-0000-0000000000a1"
ZONE = "21000000-0000-0000-0000-0000000000a1"
AT = "2026-10-30T10:00:00+00:00"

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


class FakeConsent:
    def __init__(self, active):
        self._active = active
    def egress_consent_active(self, scope):
        return self._active


def ev(**kw):
    base = {"event_type": "fall_suspected", "subject_ref": ASSET,
            "floor_id": FLOOR, "zone_id": ZONE, "occurred_at": AT}
    base.update(kw)
    return base


def ext_map(flag):
    return {e["url"].rsplit("/", 1)[-1]: e["valueString"] for e in flag.get("extension", [])}


def main():
    # ── 映射 allow：長照權威碼 ──
    flag = map_event_to_flag(ev())
    record("map：resourceType=Flag、status=active", flag["resourceType"] == "Flag" and flag["status"] == "active")
    record("map：category system+code=safety",
           flag["category"][0]["coding"][0]["system"] == CATEGORY_SYSTEM
           and flag["category"][0]["coding"][0]["code"] == "safety")
    record("map：權威碼 fall_suspected→fall-suspected（ltc system）",
           flag["code"]["coding"][0]["code"] == "fall-suspected"
           and flag["code"]["coding"][0]["system"] == LTC_CODE_SYSTEM)
    record("map：subject opaque identifier（asset-ref system、無 display/reference）",
           flag["subject"]["identifier"]["system"] == ASSET_REF_SYSTEM
           and flag["subject"]["identifier"]["value"] == ASSET
           and "display" not in flag["subject"] and "reference" not in flag["subject"])
    em = ext_map(flag)
    record("map：severity=critical（SOS/fall）＋floor/zone extension",
           em.get("flag-severity") == "critical" and em.get("location-floor") == FLOOR
           and em.get("location-zone") == ZONE)
    record("map：validate_flag 嚴格通過", validate_flag(flag) == [])

    # external_ref 優先＋用 external-ref system（namespace 不混淆）。
    f2 = map_event_to_flag(ev(external_ref="org-opaque-001"))
    record("map：external_ref 用 external-ref system（辨鍵種）",
           f2["subject"]["identifier"]["system"] == EXTERNAL_REF_SYSTEM
           and f2["subject"]["identifier"]["value"] == "org-opaque-001")

    record("map：geofence_exit→geofence-exit(warning)",
           map_event_to_flag(ev(event_type="geofence_exit"))["code"]["coding"][0]["code"] == "geofence-exit")
    record("map：immobility_suspected→immobility-suspected(warning)",
           ext_map(map_event_to_flag(ev(event_type="immobility_suspected"))).get("flag-severity") == "warning")

    # 無 floor/zone → 仍產合法 Flag（dependency）。
    f4 = map_event_to_flag({"event_type": "sos", "subject_ref": ASSET, "occurred_at": AT})
    record("dependency：無 floor/zone 仍產合法 Flag", validate_flag(f4) == []
           and ext_map(f4).get("flag-severity") == "critical")

    # ── 缺碼不捏（R-FHIR-CODE-GAP）：geofence_enter/dwell → MappingUnavailable ──
    expect_raises("缺碼 geofence_enter → MappingUnavailable（不捏碼）", MappingUnavailable,
                  lambda: map_event_to_flag(ev(event_type="geofence_enter")))
    expect_raises("缺碼 dwell → MappingUnavailable（不捏碼）", MappingUnavailable,
                  lambda: map_event_to_flag(ev(event_type="dwell")))
    record("碼表為權威碼（safety 4＋dispatch 3）、不含 geofence_enter/dwell",
           set(EVENT_CODE_MAP) == {"sos", "fall_suspected", "immobility_suspected", "geofence_exit",
                                   "dispatch_available", "dispatch_assigned", "off_site"})

    # ── 去敏/遮罩閘（紅線活證，含巢狀＋external_ref 真名）──
    expect_raises("deny 頂層 latitude → PiiLeakBlocked", PiiLeakBlocked,
                  lambda: map_event_to_flag(ev(latitude=25.03)))
    expect_raises("deny **巢狀** meta.latitude → PiiLeakBlocked（遞迴掃）", PiiLeakBlocked,
                  lambda: map_event_to_flag(ev(meta={"latitude": 25.03})))
    expect_raises("deny 巢狀 context.name（真名鍵）→ PiiLeakBlocked", PiiLeakBlocked,
                  lambda: map_event_to_flag(ev(context={"name": "王小明"})))
    expect_raises("deny external_ref 含中文（疑真名）→ PiiLeakBlocked", PiiLeakBlocked,
                  lambda: map_event_to_flag(ev(subject_ref=None, external_ref="王小明")))
    expect_raises("deny external_ref 含空白（疑真名）→ PiiLeakBlocked", PiiLeakBlocked,
                  lambda: map_event_to_flag(ev(subject_ref=None, external_ref="John Smith")))

    # ── MappingUnavailable / ValidationError ──
    expect_raises("deny event_type 無對映（temperature_high）→ MappingUnavailable", MappingUnavailable,
                  lambda: map_event_to_flag(ev(event_type="temperature_high")))
    expect_raises("deny occurred_at 非 ISO → ValidationError", ValidationError,
                  lambda: map_event_to_flag(ev(occurred_at="yesterday")))
    expect_raises("deny 無 subject → ValidationError", ValidationError,
                  lambda: map_event_to_flag({"event_type": "sos", "occurred_at": AT}))

    # ── 嚴格 validator 抓假綠（Codex Major）──
    def mut(**kw):
        f = {k: (v.copy() if isinstance(v, (dict, list)) else v) for k, v in flag.items()}
        f.update(kw)
        return f
    record("validate：status=inactive 被抓", any("active" in e for e in validate_flag(mut(status="inactive"))))
    record("validate：subject literal reference＋display 被抓",
           validate_flag(mut(subject={"reference": "Patient/123", "display": "王小明"})) != [])
    record("validate：座標 extension 被抓（白名單外）",
           any("白名單" in e for e in validate_flag(mut(
               extension=[{"url": "https://x/latitude", "valueString": "25.0"}]))))
    bad_sys = mut(code={"coding": [{"system": "https://evil/other", "code": "x"}], "text": "x"})
    record("validate：code system 非權威 被抓", validate_flag(bad_sys) != [])
    record("validate：period.start 非法日期 被抓",
           any("period" in e for e in validate_flag(mut(period={"start": "yesterday"}))))
    # Codex 第2輪反例（鍵集合嚴格）。
    expect_raises("deny external_ref 結尾換行（fullmatch）→ PiiLeakBlocked", PiiLeakBlocked,
                  lambda: map_event_to_flag(ev(subject_ref=None, external_ref="JohnSmith\n")))
    record("validate：subject 含額外 name 鍵 被抓",
           validate_flag(mut(subject={"identifier": {"system": ASSET_REF_SYSTEM, "value": ASSET}, "name": "x"})) != [])
    record("validate：subject 空字串 reference/display 被抓（鍵存在性）",
           validate_flag(mut(subject={"identifier": {"system": ASSET_REF_SYSTEM, "value": ASSET},
                                      "reference": "", "display": ""})) != [])
    record("validate：identifier.value 含空白 被抓",
           validate_flag(mut(subject={"identifier": {"system": ASSET_REF_SYSTEM, "value": "a b"}})) != [])
    record("validate：extension 夾帶 valueReference（真名 payload）被抓",
           validate_flag(mut(extension=[{"url": SEVERITY_EXT_URL, "valueString": "critical",
                                         "valueReference": {"display": "王小明"}}])) != [])

    # ── consent gate（fail-closed）＋produce 流 ──
    out = produce_safety_flag(FakeConsent(True), ev())
    record("produce allow：已同意 → 合法 Flag", out["resourceType"] == "Flag" and validate_flag(out) == [])
    expect_raises("produce deny：未同意 → ConsentRequired（fail-closed）", ConsentRequired,
                  lambda: produce_safety_flag(FakeConsent(False), ev()))
    expect_raises("produce deny：已同意但帶巢狀座標 → PiiLeakBlocked（紅線）", PiiLeakBlocked,
                  lambda: produce_safety_flag(FakeConsent(True), ev(meta={"longitude": 121.5})))
    try:
        produce_safety_flag(FakeConsent(False), ev())
    except Exception as exc:  # noqa: BLE001
        st, code, _ = problem_for(exc)
        record("problem_for：ConsentRequired→403 CONSENT_REQUIRED", st == 403 and code == "CONSENT_REQUIRED")

    ok = all(r[1] for r in results)
    print("\n==== 總結 %d/%d PASS ====" % (sum(1 for x in results if x[1]), len(results)), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
