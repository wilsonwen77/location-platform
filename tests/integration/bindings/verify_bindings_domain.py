#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T06B bindings domain 承重（純 Python，無容器）：識別碼正規化＋HMAC 查找雜湊＋綁定規則。

承重重點：
- HMAC 查找雜湊決定論：同 key＋等價輸入（大小寫/分隔符）→ 同雜湊；
- 金鑰敏感：不同 key → 不同雜湊；金鑰缺失 → ValidationError（domain 不內嵌金鑰）；
- 正規化等價：AA:BB:CC... 與 aabbcc... 正規化同形；壞格式 → ValidationError；
- 列舉/結構驗證（validate_create_binding）allow/deny；
- MUTATION：以「不正規化」的壞版計算雜湊 → 等價輸入得到不同雜湊（證明正規化是承重；
  若正式實作拿掉正規化，決定論斷言會轉紅）。

退出碼：全 PASS=0；任一 FAIL=1。
"""
import sys
from pathlib import Path

PLATFORM_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PLATFORM_ROOT))

from modules.bindings.domain import (  # noqa: E402
    BIND_METHODS,
    BINDING_ROLES,
    IDENTIFIER_TYPES,
    CreateBindingData,
    ValidationError,
    display_suffix,
    lookup_hash,
    normalize_identifier,
    requires_unique_active_primary,
    validate_create_binding,
    validate_timestamp,
)

KEY = b"t06b-test-hmac-key-0123456789"
KEY2 = b"t06b-test-hmac-key-DIFFERENT!"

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
    # 正規化等價（字典/BND-001：canonical 為大寫 12 hex）
    record("正規化 ble_mac 去分隔符轉大寫（AA:BB:CC:00:11:22 → AABBCC001122）",
           normalize_identifier("ble_mac", "AA:BB:CC:00:11:22") == "AABBCC001122",
           normalize_identifier("ble_mac", "AA:BB:CC:00:11:22"))
    record("正規化 ble_mac 小寫輸入也轉大寫（aa-bb-cc-00-11-22 → AABBCC001122）",
           normalize_identifier("ble_mac", "aa-bb-cc-00-11-22") == "AABBCC001122")
    record("正規化 ble_mac BND-001 混合分隔（'aa:bb-cc dd ee ff' → AABBCCDDEEFF）",
           normalize_identifier("ble_mac", "aa:bb-cc dd ee ff") == "AABBCCDDEEFF")
    record("正規化 uwb_eui 去分隔符轉大寫（16 hex）",
           normalize_identifier("uwb_eui", "01-23-45-67-89-ab-cd-ef") == "0123456789ABCDEF")
    record("正規化 imei 去空白與連字號（'35-1234 5678 9012 3' → 15 位數）",
           normalize_identifier("imei", "35-1234 5678 9012 3") == "351234567890123")
    record("正規化 serial 去前後空白、保留大小寫（'  SN-A1  ' → 'SN-A1'）",
           normalize_identifier("serial", "  SN-A1  ") == "SN-A1")

    # HMAC 決定論＋等價
    h_upper = lookup_hash(KEY, "ble_mac", "AA:BB:CC:00:11:22")
    h_lower = lookup_hash(KEY, "ble_mac", "aabbcc001122")
    record("HMAC 決定論＋等價：大小寫/分隔符不同但正規化同 → 同雜湊", h_upper == h_lower,
           "len=%d" % len(h_upper))
    record("HMAC 輸出為 32 bytes（SHA-256）", isinstance(h_upper, bytes) and len(h_upper) == 32)

    # 金鑰敏感
    record("HMAC 金鑰敏感：不同 key → 不同雜湊",
           lookup_hash(KEY, "ble_mac", "aabbcc001122") != lookup_hash(KEY2, "ble_mac", "aabbcc001122"))
    # 金鑰缺失
    record("HMAC 金鑰缺失（空 bytes）→ ValidationError（domain 不內嵌金鑰）",
           raises(lambda: lookup_hash(b"", "ble_mac", "aabbcc001122"), ValidationError))
    record("HMAC 金鑰型別錯（str）→ ValidationError",
           raises(lambda: lookup_hash("notbytes", "ble_mac", "aabbcc001122"), ValidationError))

    # 壞格式
    record("ble_mac 壞格式 → ValidationError", raises(lambda: normalize_identifier("ble_mac", "xyz"), ValidationError))
    record("imei 壞格式（非 15 數字）→ ValidationError", raises(lambda: normalize_identifier("imei", "12345"), ValidationError))
    record("imei 非 ASCII 全形數字 → ValidationError（ASCII-only）",
           raises(lambda: normalize_identifier("imei", "３５1234567890123"), ValidationError))
    record("uwb_eui 壞格式（非 16 hex）→ ValidationError", raises(lambda: normalize_identifier("uwb_eui", "0123"), ValidationError))
    record("identifier_type 非列舉 → ValidationError", raises(lambda: normalize_identifier("bogus", "x"), ValidationError))

    # display_suffix
    record("display_suffix 取正規化末 4 碼", display_suffix("ble_mac", "AA:BB:CC:00:11:22") == "1122",
           display_suffix("ble_mac", "AA:BB:CC:00:11:22"))

    # validate_create_binding allow/deny
    good = {"asset_id": "a7000000-0000-0000-0000-0000000000a1", "identifier_type": "ble_mac",
            "identifier_value": "aa:bb:cc:00:11:22", "binding_role": "primary_tag", "bind_method": "manual"}
    cbd = validate_create_binding(good)
    record("validate_create_binding allow → CreateBindingData", isinstance(cbd, CreateBindingData) and cbd.binding_role == "primary_tag")
    record("validate_create_binding 多餘欄位 → ValidationError",
           raises(lambda: validate_create_binding(dict(good, evil=1)), ValidationError))
    record("validate_create_binding 非 UUID asset_id → ValidationError",
           raises(lambda: validate_create_binding(dict(good, asset_id="notuuid")), ValidationError))
    record("validate_create_binding binding_role 非列舉 → ValidationError",
           raises(lambda: validate_create_binding(dict(good, binding_role="bogus")), ValidationError))
    record("validate_create_binding bind_method 非列舉 → ValidationError",
           raises(lambda: validate_create_binding(dict(good, bind_method="bogus")), ValidationError))
    record("validate_create_binding identifier_value 過短(<4) → ValidationError",
           raises(lambda: validate_create_binding(dict(good, identifier_value="aa")), ValidationError))

    # 規則
    record("requires_unique_active_primary：primary_tag=True、其他=False",
           requires_unique_active_primary("primary_tag") is True
           and requires_unique_active_primary("tracker") is False
           and requires_unique_active_primary("companion_mobile") is False)

    # validate_timestamp 嚴格化（T06C 承接 T06B 殘留）
    record("validate_timestamp tz-aware（+08:00）通過", validate_timestamp("2026-07-01T00:00:00+08:00") == "2026-07-01T00:00:00+08:00")
    record("validate_timestamp Z（UTC）通過", validate_timestamp("2026-07-01T00:00:00Z") == "2026-07-01T00:00:00Z")
    record("validate_timestamp 純日期 '2026-07-01' → ValidationError", raises(lambda: validate_timestamp("2026-07-01"), ValidationError))
    record("validate_timestamp 無時區 '2026-07-01T00:00:00' → ValidationError", raises(lambda: validate_timestamp("2026-07-01T00:00:00"), ValidationError))
    record("validate_timestamp 垃圾字串 → ValidationError", raises(lambda: validate_timestamp("not-a-timestamp"), ValidationError))
    record("validate_timestamp 空字串 → ValidationError", raises(lambda: validate_timestamp(""), ValidationError))

    # 列舉完整性（對字典）
    record("列舉對字典：IDENTIFIER_TYPES 6／BINDING_ROLES 4／BIND_METHODS 5",
           len(IDENTIFIER_TYPES) == 6 and len(BINDING_ROLES) == 4 and len(BIND_METHODS) == 5)

    # ── MUTATION 承重：拿掉正規化的壞版，使「等價輸入→同雜湊」轉紅 ──────────
    import hashlib
    import hmac as _hmac

    def broken_lookup_hash(key, itype, raw):
        # 故意不正規化（直接雜湊原字串）＝模擬「正規化被拿掉」的退化實作。
        return _hmac.new(key, raw.encode("utf-8"), hashlib.sha256).digest()

    broken_equiv = broken_lookup_hash(KEY, "ble_mac", "AA:BB:CC:00:11:22") == broken_lookup_hash(KEY, "ble_mac", "aabbcc001122")
    record("MUTATION：壞版（不正規化）使等價輸入得到『不同』雜湊（證明正規化承重）",
           broken_equiv is False)
    record("MUTATION 對照：正式版同情境仍為『同』雜湊（承重閉合）",
           lookup_hash(KEY, "ble_mac", "AA:BB:CC:00:11:22") == lookup_hash(KEY, "ble_mac", "aabbcc001122"))

    ok = all(r[1] for r in results)
    print("\n==== 總結 %d/%d PASS ====" % (sum(1 for r in results if r[1]), len(results)), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
