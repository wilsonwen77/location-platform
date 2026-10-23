#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-T07B ingestion domain 承重（純 Python，無容器）：批次/逐筆驗證＋payload_sha256 冪等判定＋綁定解析回填。

承重重點（對齊契約 ObservationBatchRequest/ObservationInput、字典 §5.1/§5.2、migration 0010 CHECK）：
- 封套驗證（硬失敗→400/413）：batch_id/device_id UUID、sent_at tz-aware、sequence_start/end>=0 且 end>=start、
  observations 1..100（>100→BatchTooLarge＝413）、additionalProperties=false。
- 逐筆驗證（軟失敗→item_errors、部分接受）：必填（id/sequence_no/source_type/observed_at/simulated）、
  source_type/motion_state 列舉、latitude/longitude 成對且範圍、accuracy[0,10000]、rssi[-127,20]、battery[0,100]、
  ble_associated_gps 需 companion_tag_seen_at、observed_at tz-aware、sequence_no∈[start,end]、extra 欄位拒。
- payload_sha256：規範化序列化（sort_keys）決定論→同內容同雜湊、鍵序無關、異內容異雜湊、64 lowercase hex。
- 冪等（字典 §5.1，id＝冪等鍵）：同 (device,batch) 既存同 hash→冪等重放；異 hash→IdempotencyConflict(INGEST_IDEMPOTENCY_CONFLICT)；無既存→新建。
- 綁定解析（dependency，經 port）：每筆 accepted 以 observed_at 查裝置當時 asset；無綁定→asset_id 留空、不拒批。
- 部分接受聚合：accepted/partial/rejected（全有效=accepted、部分=partial、全無效=rejected）。
- MUTATION：壞版 payload hash（不 sort_keys）使鍵序不同→雜湊不同，證明規範化承重；正式版鍵序無關仍同。

退出碼：全 PASS=0；任一 FAIL=1。
"""
import sys
from pathlib import Path

PLATFORM_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PLATFORM_ROOT))

from modules.ingestion.domain import (  # noqa: E402
    INGEST_STATUSES,
    MAX_BATCH_ITEMS,
    MOTION_STATES,
    SOURCE_TYPES,
    BatchEnvelope,
    BatchTooLarge,
    IdempotencyConflict,
    ObservationItem,
    ValidationError,
    compute_payload_sha256,
    is_uuid,
    validate_batch_envelope,
    validate_observation_item,
    validate_timestamp,
)
from modules.ingestion.application import IngestResult, ingest_batch  # noqa: E402

DEV = "d0000000-0000-0000-0000-0000000000d1"
BATCH = "b0000000-0000-0000-0000-0000000000b1"
ASSET = "a0000000-0000-0000-0000-0000000000a1"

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


def item(**over):
    base = {
        "id": "11111111-1111-1111-1111-111111111111",
        "sequence_no": 0,
        "source_type": "gps",
        "observed_at": "2026-07-01T00:00:00Z",
        "simulated": False,
        "latitude": 25.0,
        "longitude": 121.5,
    }
    base.update(over)
    for k in [k for k, v in base.items() if v is _DROP]:
        del base[k]
    return base


_DROP = object()


def batch(items=None, **over):
    base = {
        "batch_id": BATCH,
        "device_id": DEV,
        "sent_at": "2026-07-01T00:00:01Z",
        "sequence_start": 0,
        "sequence_end": 10,
        "observations": [item()] if items is None else items,
    }
    base.update(over)
    return base


class FakeStore:
    """既存 payload_sha 查詢 port 替身。existing=None→無既存；str→既存該 hash。"""

    def __init__(self, existing=None):
        self.existing = existing
        self.calls = []

    def get_existing_payload_sha(self, device_id, batch_id):
        self.calls.append((device_id, batch_id))
        return self.existing


class FakeResolver:
    """綁定解析 port 替身。mapping[device_id]=asset_id；未命中→None（無綁定）。"""

    def __init__(self, mapping=None):
        self.mapping = mapping or {}
        self.calls = []

    def resolve_asset_id(self, device_id, observed_at):
        self.calls.append((device_id, observed_at))
        return self.mapping.get(device_id)


def main():
    # ── 封套驗證 ─────────────────────────────────────────────
    env, obs = validate_batch_envelope(batch())
    record("封套 allow → BatchEnvelope，item_count=1", isinstance(env, BatchEnvelope) and env.item_count == 1 and len(obs) == 1)
    record("封套 batch_id 非 UUID → ValidationError", raises(lambda: validate_batch_envelope(batch(batch_id="nope")), ValidationError))
    record("封套 device_id 非 UUID → ValidationError", raises(lambda: validate_batch_envelope(batch(device_id="nope")), ValidationError))
    record("封套 缺 batch_id → ValidationError", raises(lambda: validate_batch_envelope({k: v for k, v in batch().items() if k != "batch_id"}), ValidationError))
    record("封套 sent_at 無時區 → ValidationError", raises(lambda: validate_batch_envelope(batch(sent_at="2026-07-01T00:00:01")), ValidationError))
    record("封套 sequence_start 負 → ValidationError", raises(lambda: validate_batch_envelope(batch(sequence_start=-1)), ValidationError))
    record("封套 sequence_end < start → ValidationError", raises(lambda: validate_batch_envelope(batch(sequence_start=5, sequence_end=4)), ValidationError))
    record("封套 observations 空陣列 → ValidationError（minItems 1）", raises(lambda: validate_batch_envelope(batch(items=[])), ValidationError))
    record("封套 observations 非陣列 → ValidationError", raises(lambda: validate_batch_envelope(batch(items={})), ValidationError))
    record("封套 >100 筆 → BatchTooLarge（413）", raises(lambda: validate_batch_envelope(batch(items=[item(id="%08d-1111-1111-1111-111111111111" % i, sequence_no=i) for i in range(101)], sequence_end=200)), BatchTooLarge))
    record("封套 多餘欄位 → ValidationError", raises(lambda: validate_batch_envelope(dict(batch(), evil=1)), ValidationError))
    record("BatchTooLarge 是 ValidationError 子類（呼叫端可統一捕捉）", issubclass(BatchTooLarge, ValidationError))

    # ── 逐筆驗證 ─────────────────────────────────────────────
    it = validate_observation_item(item(), 0, 10)
    record("逐筆 allow → ObservationItem", isinstance(it, ObservationItem) and it.source_type == "gps")
    record("逐筆 缺 source_type → ValidationError", raises(lambda: validate_observation_item({k: v for k, v in item().items() if k != "source_type"}, 0, 10), ValidationError))
    record("逐筆 id 非 UUID → ValidationError", raises(lambda: validate_observation_item(item(id="nope"), 0, 10), ValidationError))
    record("逐筆 source_type 非列舉 → ValidationError", raises(lambda: validate_observation_item(item(source_type="laser"), 0, 10), ValidationError))
    record("逐筆 motion_state 非列舉 → ValidationError", raises(lambda: validate_observation_item(item(motion_state="running"), 0, 10), ValidationError))
    record("逐筆 motion_state 合法列舉 → ok", validate_observation_item(item(motion_state="walking"), 0, 10).motion_state == "walking")
    record("逐筆 observed_at 無時區 → ValidationError", raises(lambda: validate_observation_item(item(observed_at="2026-07-01T00:00:00"), 0, 10), ValidationError))
    record("逐筆 latitude 超範圍(91) → ValidationError", raises(lambda: validate_observation_item(item(latitude=91.0), 0, 10), ValidationError))
    record("逐筆 longitude 超範圍(181) → ValidationError", raises(lambda: validate_observation_item(item(longitude=181.0), 0, 10), ValidationError))
    record("逐筆 latitude 無 longitude（未成對）→ ValidationError", raises(lambda: validate_observation_item(item(longitude=_DROP), 0, 10), ValidationError))
    record("逐筆 longitude 無 latitude（未成對）→ ValidationError", raises(lambda: validate_observation_item(item(latitude=_DROP), 0, 10), ValidationError))
    record("逐筆 兩者皆無（純非 GPS）→ ok", isinstance(validate_observation_item(item(latitude=_DROP, longitude=_DROP, source_type="ble_rssi", rssi_dbm=-60), 0, 10), ObservationItem))
    record("逐筆 rssi 超範圍(21) → ValidationError", raises(lambda: validate_observation_item(item(rssi_dbm=21), 0, 10), ValidationError))
    record("逐筆 rssi 低界(-128) → ValidationError", raises(lambda: validate_observation_item(item(rssi_dbm=-128), 0, 10), ValidationError))
    record("逐筆 battery 超範圍(101) → ValidationError", raises(lambda: validate_observation_item(item(battery_pct=101), 0, 10), ValidationError))
    record("逐筆 accuracy 負 → ValidationError", raises(lambda: validate_observation_item(item(accuracy_m=-1), 0, 10), ValidationError))
    record("逐筆 accuracy 超上界(10001) → ValidationError", raises(lambda: validate_observation_item(item(accuracy_m=10001), 0, 10), ValidationError))
    record("逐筆 ble_associated_gps 缺 companion → ValidationError", raises(lambda: validate_observation_item(item(source_type="ble_associated_gps"), 0, 10), ValidationError))
    record("逐筆 ble_associated_gps 有 companion → ok", validate_observation_item(item(source_type="ble_associated_gps", companion_tag_seen_at="2026-07-01T00:00:00Z"), 0, 10).source_type == "ble_associated_gps")
    record("逐筆 sequence_no 超出 [start,end] → ValidationError", raises(lambda: validate_observation_item(item(sequence_no=11), 0, 10), ValidationError))
    record("逐筆 多餘欄位 → ValidationError", raises(lambda: validate_observation_item(item(evil=1), 0, 10), ValidationError))
    record("逐筆 simulated 非 bool → ValidationError", raises(lambda: validate_observation_item(item(simulated="yes"), 0, 10), ValidationError))
    record("逐筆 顯式 null（accuracy_m=null）→ ValidationError（契約無 nullable，省略≠null）", raises(lambda: validate_observation_item(item(accuracy_m=None), 0, 10), ValidationError))
    record("逐筆 顯式 null（motion_state=null）→ ValidationError", raises(lambda: validate_observation_item(item(motion_state=None), 0, 10), ValidationError))
    record("逐筆 顯式 null（floor_id=null）→ ValidationError", raises(lambda: validate_observation_item(item(floor_id=None), 0, 10), ValidationError))
    record("validate_timestamp 空格分隔（'2026-07-01 00:00:00+00:00'）→ ValidationError（須 'T'）", raises(lambda: validate_timestamp("2026-07-01 00:00:00+00:00"), ValidationError))
    record("validate_timestamp 非 'T' 分隔（'2026-07-01X00:00:00Z'）→ ValidationError（嚴格 RFC3339）", raises(lambda: validate_timestamp("2026-07-01X00:00:00Z"), ValidationError))
    record("validate_timestamp 小寫 't' 分隔 → ValidationError（契約用大寫 T）", raises(lambda: validate_timestamp("2026-07-01t00:00:00Z"), ValidationError))
    record("逐筆 latitude=NaN → ValidationError（非有限值）", raises(lambda: validate_observation_item(item(latitude=float("nan"), longitude=float("nan")), 0, 10), ValidationError))
    record("逐筆 accuracy_m=Infinity → ValidationError（非有限值）", raises(lambda: validate_observation_item(item(accuracy_m=float("inf")), 0, 10), ValidationError))
    record("逐筆 altitude_m=-Infinity → ValidationError（非有限值）", raises(lambda: validate_observation_item(item(altitude_m=float("-inf")), 0, 10), ValidationError))

    # ── payload_sha256 ───────────────────────────────────────
    h1 = compute_payload_sha256(batch())
    h2 = compute_payload_sha256(batch())
    record("payload_sha256 決定論：同內容→同雜湊", h1 == h2)
    record("payload_sha256 為 64 lowercase hex", len(h1) == 64 and all(c in "0123456789abcdef" for c in h1))
    reordered = {"observations": [item()], "sequence_end": 10, "sequence_start": 0, "sent_at": "2026-07-01T00:00:01Z", "device_id": DEV, "batch_id": BATCH}
    record("payload_sha256 鍵序無關（規範化）", compute_payload_sha256(reordered) == h1)
    record("payload_sha256 異內容→異雜湊", compute_payload_sha256(batch(sequence_end=11)) != h1)

    # ── application.ingest_batch ─────────────────────────────
    r = ingest_batch(FakeStore(None), FakeResolver({DEV: ASSET}), batch())
    record("ingest allow：status=accepted、accepted=1、rejected=0", isinstance(r, IngestResult) and r.status == "accepted" and r.accepted_count == 1 and r.rejected_count == 0)
    record("ingest 回填 asset_id（綁定解析）", r.items[0]["asset_id"] == ASSET)
    record("ingest payload_sha256 一致附在結果", r.payload_sha256 == h1)
    record("ingest 新建非重放：idempotent_replay=False", r.idempotent_replay is False)

    two = [item(sequence_no=0), item(id="22222222-2222-2222-2222-222222222222", sequence_no=1, source_type="laser")]
    rp = ingest_batch(FakeStore(None), FakeResolver({DEV: ASSET}), batch(items=two))
    record("ingest partial：1 有效 1 無效→status=partial、accepted=1、rejected=1", rp.status == "partial" and rp.accepted_count == 1 and rp.rejected_count == 1)
    record("ingest partial：item_errors 含 1 筆且帶索引", len(rp.item_errors) == 1 and rp.item_errors[0].get("index") == 1)
    record("ingest partial：item_errors 帶穩定 code（供 T07C→Problem 映射）", rp.item_errors[0].get("code") == "OBSERVATION_INVALID")

    allbad = [item(source_type="laser"), item(id="22222222-2222-2222-2222-222222222222", sequence_no=1, source_type="bogus")]
    rb = ingest_batch(FakeStore(None), FakeResolver({DEV: ASSET}), batch(items=allbad))
    record("ingest 全無效→status=rejected、accepted=0", rb.status == "rejected" and rb.accepted_count == 0 and rb.rejected_count == 2)

    # dependency：無綁定→asset_id 留空、不拒批
    rn = ingest_batch(FakeStore(None), FakeResolver({}), batch())
    record("ingest 無綁定→asset_id None、仍 accepted（不拒批）", rn.items[0]["asset_id"] is None and rn.status == "accepted")
    resolver = FakeResolver({DEV: ASSET})
    ingest_batch(FakeStore(None), resolver, batch(items=[item(sequence_no=0), item(id="22222222-2222-2222-2222-222222222222", sequence_no=1)]))
    record("ingest 綁定解析對每筆 accepted 以 observed_at 呼叫（dependency）", resolver.calls == [(DEV, "2026-07-01T00:00:00Z"), (DEV, "2026-07-01T00:00:00Z")])

    # 冪等
    sha = compute_payload_sha256(batch())
    rr = ingest_batch(FakeStore(sha), FakeResolver({DEV: ASSET}), batch())
    record("ingest 冪等重放：既存同 hash→idempotent_replay=True、counts 不變", rr.idempotent_replay is True and rr.accepted_count == 1 and rr.status == "accepted")
    record("ingest 冪等衝突：既存異 hash→IdempotencyConflict(INGEST_IDEMPOTENCY_CONFLICT)", raises(lambda: ingest_batch(FakeStore("0" * 64), FakeResolver({DEV: ASSET}), batch()), IdempotencyConflict))

    # 列舉完整性（對字典/契約）
    record("列舉對字典/契約：SOURCE_TYPES 7／MOTION_STATES 5／INGEST_STATUSES 4／MAX 100", len(SOURCE_TYPES) == 7 and len(MOTION_STATES) == 5 and len(INGEST_STATUSES) == 4 and MAX_BATCH_ITEMS == 100)
    record("validate_timestamp tz-aware 通過、純日期拒", validate_timestamp("2026-07-01T00:00:00Z") == "2026-07-01T00:00:00Z" and raises(lambda: validate_timestamp("2026-07-01"), ValidationError))
    record("is_uuid 正確判定", is_uuid(DEV) is True and is_uuid("nope") is False)

    # ── MUTATION 承重：拿掉規範化（不 sort_keys）使鍵序不同→雜湊不同 ──────────
    import hashlib
    import json as _json

    def broken_payload_sha(body):
        # 故意不 sort_keys（依插入序序列化）＝模擬「規範化被拿掉」的退化實作。
        return hashlib.sha256(_json.dumps(body, ensure_ascii=False).encode("utf-8")).hexdigest()

    broken_same = broken_payload_sha(batch()) == broken_payload_sha(reordered)
    record("MUTATION：壞版（不規範化）使鍵序不同→雜湊『不同』（證明規範化承重）", broken_same is False)
    record("MUTATION 對照：正式版鍵序不同仍『同』雜湊（承重閉合）", compute_payload_sha256(batch()) == compute_payload_sha256(reordered))

    ok = all(r[1] for r in results)
    print("\n==== 總結 %d/%d PASS ====" % (sum(1 for r in results if r[1]), len(results)), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
