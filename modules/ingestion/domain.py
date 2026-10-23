"""ingestion 領域模型：觀測批次/逐筆驗證、payload_sha256 規範化雜湊、冪等判定用例外。

純標準庫（json/hashlib/re/uuid/datetime/dataclasses），不依賴 fastapi/sqlalchemy，供 application/adapter
共用與單元測試。對齊契約 ObservationBatchRequest/ObservationInput、資料字典 §5.1（observation_batches）／
§5.2（observations）、migration 0010 的 CHECK 與列舉。

鐵則（承接 T04/T07A/意圖卡）：
- request 絕不攜帶 tenant/installation；一律由 DB 情境函式＋RLS 決定（寫入於 adapter，T07C）。
- 封套硬失敗（結構/型別/數量/序列區間）→ ValidationError（>100 筆→BatchTooLarge＝413）；整批不進。
- 逐筆軟失敗（單筆欄位違規）→ 由 application 收集成 item_errors，部分接受（accepted/partial/rejected）。
- payload_sha256＝規範化序列化（sort_keys）後 SHA-256 hex：等價內容（鍵序不同）→ 同雜湊，才能可靠冪等判定。
- observed_at/sent_at 須 tz-aware ISO-8601（承接 T06B validate_timestamp 嚴格化；無時區語意不定一律拒）。
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

# 契約/字典/0010 列舉（逐條對齊）。
SOURCE_TYPES = ("gps", "ble_associated_gps", "ble_rssi", "wifi_scan", "uwb_range", "manual", "simulator")
MOTION_STATES = ("unknown", "still", "walking", "vehicle", "vibration")
INGEST_STATUSES = ("accepted", "partial", "rejected", "processed")
MAX_BATCH_ITEMS = 100  # 契約 maxItems 100／字典 §5.1 item_count BETWEEN 1 AND 100

# 嚴格 RFC3339（PG timestamptz 可 cast 子集）：大寫 T、YYYY-MM-DD、HH:MM:SS、選配 .ffffff(1-6)、Z 或 ±HH:MM。
_RFC3339_STRICT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?([+-](0\d|1[0-5]):[0-5]\d|Z)$")


# ── 領域例外 ──────────────────────────────────────────────
class ValidationError(Exception):
    """封套或逐筆結構/值不合法。封套層→HTTP 400；逐筆層由 application 收集成 item_errors。"""


class BatchTooLarge(ValidationError):
    """observations 超過 100 筆（或封套宣告超量）＝契約 413。ValidationError 子類，呼叫端可統一捕捉後再分流。"""


class IdempotencyConflict(Exception):
    """同 (device_id, batch id) 既存批次但 payload_sha256 不同＝INGEST_IDEMPOTENCY_CONFLICT（字典 §5.1）→HTTP 409。"""


def is_uuid(value: Any) -> bool:
    # 僅接受 PG uuid 型別可 cast 的形式；拒 urn:uuid:/uuid: 前綴與前後空白
    # （Python uuid.UUID 寬容接受、PG cast 不收→22P02；若通過 domain 落到 adapter 會整批 400，M2）。
    if not isinstance(value, str) or value != value.strip():
        return False
    low = value.lower()
    if "urn:" in low or "uuid:" in low:
        return False
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


def validate_timestamp(value: Any) -> str:
    """驗 tz-aware ISO-8601（對齊 timestamptz/UTC 語意）；純日期/無時區/垃圾/空→ValidationError。

    承接 T06B/T06C：無時區會依 DB session 時區解讀、語意不定，一律拒；必須帶偏移或結尾 Z。
    """
    if not isinstance(value, str) or value.strip() == "":
        raise ValidationError("timestamp 必須是非空字串")
    s = value.strip()
    # 嚴格 RFC3339（PostgreSQL timestamptz 可 cast 之子集）：大寫 'T'、YYYY-MM-DD、HH:MM:SS、
    # 選配小數秒 .ffffff(1-6)、結尾 Z 或 ±HH:MM。以正則整體把關「datetime.fromisoformat 寬容接受、
    # 但 PG cast 不收」之形式（ISO 週日期/序日/怪分隔/怪時區等），否則單筆壞時間落到 adapter→22007／
    # DataError→整批 400（Codex R1 Major：fromisoformat 比 PG 寬鬆）。regex ⊂ PG 可接受集，故不誤放。
    if not _RFC3339_STRICT.match(s):
        raise ValidationError("timestamp 須為嚴格 RFC3339（YYYY-MM-DDTHH:MM:SS[.ffffff](Z|±HH:MM)）: %r" % value)
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        raise ValidationError("timestamp 日期/時間值不存在（非合法 ISO-8601）: %r" % value)
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValidationError("timestamp 須帶時區（tz-aware）: %r" % value)
    # 時區偏移上限：PostgreSQL timestamptz 之 MAX_TZDISP=±15:59:59；正則允許到 ±23:59，故此處補
    # 幅度檢查，否則 +16:00..+23:59 通過正則/fromisoformat 卻落 adapter→22007→整批 400（Codex R2 Major）。
    if abs(dt.utcoffset()) > timedelta(hours=15, minutes=59):
        raise ValidationError("timestamp 時區偏移超出 PostgreSQL 上限 ±15:59（MAX_TZDISP）: %r" % value)
    return value


def _require_int(body: Dict[str, Any], key: str, minimum: Optional[int] = None) -> int:
    v = body.get(key)
    # bool 是 int 子類，明確排除（避免 True 被當 1）。
    if not isinstance(v, int) or isinstance(v, bool):
        raise ValidationError("%s 必須是整數" % key)
    if minimum is not None and v < minimum:
        raise ValidationError("%s 須 >= %d" % (key, minimum))
    return v


def _optional_number(body: Dict[str, Any], key: str, lo: Optional[float], hi: Optional[float]) -> Optional[float]:
    if key not in body or body.get(key) is None:
        return None
    v = body.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValidationError("%s 必須是數值" % key)
    if not math.isfinite(v):
        # json 預設會把 NaN/Infinity 解析為 float；JSON/OpenAPI number 不允許非有限值，一律拒
        # （否則 NaN 的範圍比較恆為 False 會誤放行；Codex R2 Major）。
        raise ValidationError("%s 不接受非有限數值（NaN/Infinity）" % key)
    if lo is not None and v < lo:
        raise ValidationError("%s 須 >= %s" % (key, lo))
    if hi is not None and v > hi:
        raise ValidationError("%s 須 <= %s" % (key, hi))
    return float(v)


# ── 封套（§5.1）──────────────────────────────────────────
@dataclass(frozen=True)
class BatchEnvelope:
    batch_id: str
    device_id: str
    sent_at: str
    sequence_start: int
    sequence_end: int
    item_count: int


_BATCH_ALLOWED = {"batch_id", "device_id", "sent_at", "sequence_start", "sequence_end", "observations"}


def validate_batch_envelope(body: Any) -> Tuple[BatchEnvelope, List[Any]]:
    """封套層驗證（契約 ObservationBatchRequest；硬失敗→400/413）。回 (BatchEnvelope, 原始 observations list)。

    不逐筆驗 observations 內容（屬部分接受，由 application 走 validate_observation_item 收集 item_errors）。
    """
    if not isinstance(body, dict):
        raise ValidationError("request body 必須是 JSON 物件")
    extra = set(body.keys()) - _BATCH_ALLOWED
    if extra:
        raise ValidationError("封套不允許的欄位: %s" % ",".join(sorted(extra)))
    missing = _BATCH_ALLOWED - set(body.keys())
    if missing:
        raise ValidationError("封套缺必填欄位: %s" % ",".join(sorted(missing)))
    if not is_uuid(body.get("batch_id")):
        raise ValidationError("batch_id 必須是 UUID")
    if not is_uuid(body.get("device_id")):
        raise ValidationError("device_id 必須是 UUID")
    validate_timestamp(body.get("sent_at"))
    sequence_start = _require_int(body, "sequence_start", minimum=0)
    sequence_end = _require_int(body, "sequence_end", minimum=0)
    if sequence_end < sequence_start:
        raise ValidationError("sequence_end 須 >= sequence_start")
    observations = body.get("observations")
    if not isinstance(observations, list):
        raise ValidationError("observations 必須是陣列")
    if len(observations) < 1:
        raise ValidationError("observations 至少 1 筆（minItems 1）")
    if len(observations) > MAX_BATCH_ITEMS:
        raise BatchTooLarge("observations 超過 %d 筆（413）" % MAX_BATCH_ITEMS)
    return (
        BatchEnvelope(
            batch_id=body["batch_id"],
            device_id=body["device_id"],
            sent_at=body["sent_at"],
            sequence_start=sequence_start,
            sequence_end=sequence_end,
            item_count=len(observations),
        ),
        observations,
    )


# ── 逐筆（§5.2）──────────────────────────────────────────
@dataclass(frozen=True)
class ObservationItem:
    id: str
    sequence_no: int
    source_type: str
    observed_at: str
    simulated: bool
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    altitude_m: Optional[float] = None
    accuracy_m: Optional[float] = None
    floor_id: Optional[str] = None
    local_x: Optional[float] = None
    local_y: Optional[float] = None
    local_z: Optional[float] = None
    rssi_dbm: Optional[int] = None
    anchor_or_ap_id: Optional[str] = None
    companion_tag_seen_at: Optional[str] = None
    motion_state: Optional[str] = None
    battery_pct: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for k, v in self.__dict__.items():
            if v is not None:
                out[k] = v
        return out


_ITEM_ALLOWED = {
    "id", "sequence_no", "source_type", "observed_at", "simulated",
    "latitude", "longitude", "altitude_m", "accuracy_m", "floor_id",
    "local_x", "local_y", "local_z", "rssi_dbm", "anchor_or_ap_id",
    "companion_tag_seen_at", "motion_state", "battery_pct",
}
_ITEM_REQUIRED = {"id", "sequence_no", "source_type", "observed_at", "simulated"}


def validate_observation_item(raw: Any, sequence_start: int, sequence_end: int) -> ObservationItem:
    """逐筆驗證（契約 ObservationInput＋字典 §5.2/0010 CHECK）；任何違規→ValidationError。"""
    if not isinstance(raw, dict):
        raise ValidationError("observation 必須是物件")
    extra = set(raw.keys()) - _ITEM_ALLOWED
    if extra:
        raise ValidationError("observation 不允許的欄位: %s" % ",".join(sorted(extra)))
    missing = _ITEM_REQUIRED - set(raw.keys())
    if missing:
        raise ValidationError("observation 缺必填: %s" % ",".join(sorted(missing)))
    # 契約 ObservationInput 無 nullable 欄位＋additionalProperties=false：顯式 null 非「省略」，一律拒
    # （OpenAPI 3.1 未對這些欄位允許 null 型別；Codex R1 Major①）。要省略請不送該鍵。
    null_keys = sorted(k for k, v in raw.items() if v is None)
    if null_keys:
        raise ValidationError("observation 欄位不接受 null（請省略該鍵）: %s" % ",".join(null_keys))
    if not is_uuid(raw.get("id")):
        raise ValidationError("observation.id 必須是 UUID")
    sequence_no = _require_int(raw, "sequence_no", minimum=0)
    if not (sequence_start <= sequence_no <= sequence_end):
        raise ValidationError("sequence_no %d 超出批次區間 [%d,%d]" % (sequence_no, sequence_start, sequence_end))
    source_type = raw.get("source_type")
    if source_type not in SOURCE_TYPES:
        raise ValidationError("source_type 不在列舉: %r" % source_type)
    validate_timestamp(raw.get("observed_at"))
    simulated = raw.get("simulated")
    if not isinstance(simulated, bool):
        raise ValidationError("simulated 必須是 boolean")

    latitude = _optional_number(raw, "latitude", -90, 90)
    longitude = _optional_number(raw, "longitude", -180, 180)
    # 成對（0010 observations_latlong_paired：(lat IS NULL)=(long IS NULL)）。
    if (latitude is None) != (longitude is None):
        raise ValidationError("latitude/longitude 必須成對提供或同時省略")
    accuracy_m = _optional_number(raw, "accuracy_m", 0, 10000)
    battery_pct = _optional_number(raw, "battery_pct", 0, 100)
    # 數值上下限對齊 0010 DB 欄位精度，否則超量值通過 domain→DB numeric 溢位 22003→整批 400（M2）。
    altitude_m = _optional_number(raw, "altitude_m", -9999999.99, 9999999.99)       # numeric(9,2)
    local_x = _optional_number(raw, "local_x", -99999999.9999, 99999999.9999)       # numeric(12,4)
    local_y = _optional_number(raw, "local_y", -99999999.9999, 99999999.9999)
    local_z = _optional_number(raw, "local_z", -99999999.9999, 99999999.9999)

    rssi_dbm = None
    if raw.get("rssi_dbm") is not None:
        rv = raw.get("rssi_dbm")
        if isinstance(rv, bool) or not isinstance(rv, int):
            raise ValidationError("rssi_dbm 必須是整數")
        if not (-127 <= rv <= 20):
            raise ValidationError("rssi_dbm 須介於 [-127,20]")
        rssi_dbm = rv

    motion_state = raw.get("motion_state")
    if motion_state is not None and motion_state not in MOTION_STATES:
        raise ValidationError("motion_state 不在列舉: %r" % motion_state)

    companion_tag_seen_at = raw.get("companion_tag_seen_at")
    if companion_tag_seen_at is not None:
        validate_timestamp(companion_tag_seen_at)
    # ble_associated_gps 需 companion（0010 observations_companion_required）。
    if source_type == "ble_associated_gps" and companion_tag_seen_at is None:
        raise ValidationError("source_type=ble_associated_gps 需 companion_tag_seen_at")

    floor_id = raw.get("floor_id")
    if floor_id is not None and not is_uuid(floor_id):
        raise ValidationError("floor_id 必須是 UUID")
    anchor_or_ap_id = raw.get("anchor_or_ap_id")
    if anchor_or_ap_id is not None and (not isinstance(anchor_or_ap_id, str) or len(anchor_or_ap_id) > 128):
        raise ValidationError("anchor_or_ap_id 須為 <=128 字串")

    return ObservationItem(
        id=raw["id"], sequence_no=sequence_no, source_type=source_type,
        observed_at=raw["observed_at"], simulated=simulated,
        latitude=latitude, longitude=longitude, altitude_m=altitude_m,
        accuracy_m=accuracy_m, floor_id=floor_id, local_x=local_x, local_y=local_y, local_z=local_z,
        rssi_dbm=rssi_dbm, anchor_or_ap_id=anchor_or_ap_id,
        companion_tag_seen_at=companion_tag_seen_at, motion_state=motion_state, battery_pct=battery_pct,
    )


def compute_payload_sha256(body: Any) -> str:
    """規範化序列化後 SHA-256 hex（64 lowercase）：等價內容（鍵序不同）→同雜湊，支撐冪等判定（字典 §5.1）。

    sort_keys=True 使 dict 鍵序無關；observations 陣列順序有語意（sequence），保留。
    ensure_ascii=False＋separators 緊湊，決定論。
    """
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
