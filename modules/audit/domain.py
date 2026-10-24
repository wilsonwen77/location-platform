"""audit 領域模型（PLATFORM-T13 稽核與發件匣 domain）：hash chain 稽核條目、敏感遮罩、outbox 事件 envelope 建構與驗證。純標準庫。

對齊 migration 0006（audit_log / outbox）與凍結契約 envelope.schema.json / EventEnvelope：
- audit append-only + hash chain：entry_hash 由 prev_hash ＋ 規範化欄位確定性算出（sort_keys SHA-256 hex、嚴格 JSON allow_nan=False、無 default=str）；
    verify_chain 重算並驗 prev 鏈結＋**強制可信尾端錨點**（expected_count / expected_tail_hash 必帶，缺則 fail-closed），
    偵測欄位/hash/斷鏈/刪尾/整段重算竄改（R2 Codex Major#1：錨點由「可省略」改「必帶強制」）。
- 遮罩：mask_detail 鍵正規化（camelCase 拆詞＋小寫＋- 空白 . → _）後以 token＋多詞子字串比對，涵蓋 sourceIp/sourceIP/paymentCvv/userSsn/x-forwarded-for 等，
    且以 token/詞界避免誤遮（forwarded_message 不遮）（R2 Codex Major#2）。遞迴、不改輸入、輸出僅 JSON 安全型別。
- JSON 安全（R1#3/R2#3）：detail/payload 僅允許 JSON 安全型別（dict/list/str/int/float/bool/None）；拒 bytes/bytearray/set/自訂物件/NaN/Infinity；深拷貝後深凍。
- outbox envelope（凍結 schema）：build_envelope 完整對齊契約——event_id UUIDv7（fullmatch、拒內嵌換行）、event_type dotted 3–160、
    installation/tenant/site/aggregate_id RFC4122 UUID、aggregate_type ^[a-z][a-z0-9_]{1,63}$、aggregate_version/schema_version int>=1、
    occurred_at RFC3339 UTC 尾 Z 且**真實日期可解析**（拒 2026-99-99 等非法月日時分秒，R2 Codex Major#4）、trace_id 8–64、payload JSON 物件。

確定性：domain 不自產隨機 ID／時間；event_id／occurred_at／prev_hash 由呼叫端給。
分層邊界（本卡＝純 domain）：不含任何 DB／HTTP／外部 adapter。DB grant 拒絕、published_at 欄位 UPDATE、RLS、external adapter 不回滾、
  尾端錨點之持久化/簽章（WORM/DB 承諾）屬後續 slice；本卡只提供錨點計算（compute_chain_commitment）與強制驗證介面。
對外錯誤碼（apps/api-host 映射）：AuditValidationError/OutboxValidationError→400 VALIDATION_FAILED、AuditChainBroken→500（完整性失效）。
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import re
import uuid
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping, Optional, Sequence

# 對齊 migration 0006 audit_log.actor_kind CHECK。
ACTOR_KINDS = ("principal", "service", "system", "simulator")

# varchar 長度上限（對齊 0006）。
_MAX_ACTION = 96
_MAX_RESOURCE_TYPE = 64
_MAX_RESOURCE_ID = 128

# ── 凍結契約 envelope.schema.json 規則（唯讀對齊基準）──────────────
_RE_UUID_V7 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
_RE_UUID_ANY = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
_RE_EVENT_TYPE = re.compile(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+")
_RE_AGGREGATE_TYPE = re.compile(r"[a-z][a-z0-9_]{1,63}")
_RE_OCCURRED_AT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?Z")
# 完整 RFC3339（audit occurred_at；timestamptz 可帶 Z 或 ±hh:mm 時區）。
_RE_RFC3339_TZ = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?(Z|[+-][0-9]{2}:[0-9]{2})")
# event_type 上限取 schema(160) 與 outbox 欄位 varchar(128) 之嚴者＝128（R3 Codex Major#3：避免 129 字建得成卻寫不進 DB）。
_EVENT_TYPE_MIN, _EVENT_TYPE_MAX = 3, 128
_TRACE_MIN, _TRACE_MAX = 8, 64

# ── 遮罩：允許清單（allowlist）設計（R4 收斂輪，Wilson 核准改設計）──
# 原則：預設遮罩「所有」欄位，只放行已知結構性/操作性之安全欄位；未知命名（remote_address、
# network_address、account_number、passcode…）與任何自由文字（note/message/name/description）一律預設遮罩。
# 根治黑名單無法窮舉之漏接。鍵先正規化（camelCase 拆詞＋所有非英數→_＋小寫）再比對允許清單。
_RE_CAMEL1 = re.compile(r"(.)([A-Z][a-z]+)")
_RE_CAMEL2 = re.compile(r"([a-z0-9])([A-Z])")
_ALLOWED_KEYS = frozenset((
    # 動作/操作
    "action", "operation", "method", "http_method", "verb",
    # 資源/聚合/實體（識別「型別」與既有 ID 欄位；非自由文字）
    "resource_type", "resource_id", "target_type", "target_id",
    "entity_type", "entity_id", "aggregate_type", "aggregate_id", "aggregate_version",
    # 狀態/結果/列舉
    "status", "from_status", "to_status", "state", "from_state", "to_state",
    "result", "outcome", "code", "error_code", "reason_code", "severity",
    "http_status", "status_code", "enabled", "success", "deleted", "is_latest",
    # 量測/分頁
    "duration_ms", "latency_ms", "count", "total", "page", "limit", "offset", "sort", "order",
    # 事件/分類/角色/範圍
    "event_type", "event", "category", "kind", "actor_kind", "role", "scope",
    # 變更欄位清單（僅欄位名集合，非值）/標籤
    "changed_fields", "fields", "field", "tags",
    # 時間/版本
    "occurred_at", "created_at", "updated_at", "timestamp", "version", "schema_version",
))
_REDACTION = "[REDACTED]"


class AuditValidationError(ValueError):
    """稽核條目欄位驗證失敗。"""


class OutboxValidationError(ValueError):
    """outbox envelope 欄位驗證失敗。"""


class AuditChainBroken(Exception):
    """hash chain 完整性驗證失敗（竄改、斷鏈、刪尾、整段重算，或缺可信錨點）。"""

    def __init__(self, code: str, index: Optional[int] = None, message: str = "") -> None:
        self.code = code
        self.index = index
        super().__init__("%s%s%s" % (code, "" if index is None else " @index=%d" % index,
                                     "" if not message else ": " + message))


# 必帶錨點哨兵（區分「未傳」與「傳 None」）。
_REQUIRED = object()


# ── 驗證小工具 ───────────────────────────────────────────────────
def _require_str_len(field: str, value: Any, min_len: int, max_len: int, exc) -> str:
    if not isinstance(value, str):
        raise exc("%s 必須為字串" % field)
    n = len(value)
    if n < min_len:
        raise exc("%s 長度不足（最小 %d）" % (field, min_len))
    if n > max_len:
        raise exc("%s 超過長度上限 %d" % (field, max_len))
    return value


def _require_nonempty_str(field: str, value: Any, max_len: int, exc) -> str:
    if not isinstance(value, str) or not value.strip():
        raise exc("%s 必須為非空字串" % field)
    if len(value) > max_len:
        raise exc("%s 超過長度上限 %d" % (field, max_len))
    return value


def _require_uuid(field: str, value: Any, exc) -> str:
    """任何可解析之 UUID（audit_log 欄位用；envelope 另用嚴格 pattern fullmatch）。"""
    if not isinstance(value, str):
        raise exc("%s 必須為 UUID 字串" % field)
    try:
        uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        raise exc("%s 非合法 UUID" % field)
    return value


def _require_pattern(field: str, value: Any, pat: "re.Pattern", exc) -> str:
    # fullmatch：整串比對，拒絕尾端換行等內嵌字元（R2 Codex Major#4）。
    if not isinstance(value, str) or pat.fullmatch(value) is None:
        raise exc("%s 不符契約格式 /%s/（整串比對）" % (field, pat.pattern))
    return value


def _require_rfc3339_tz(field: str, value: Any, exc) -> str:
    # audit_log.occurred_at 為 timestamptz：要求「完整 RFC3339」——必含日期＋T＋時間＋時區（Z 或 ±hh:mm）。
    # 嚴格排除 date-only（"2026-10-24"）與無時區（"2026-10-24T09:00:00"）（R4 Codex Major#2）；再以 datetime 驗真日期。
    _require_nonempty_str(field, value, 64, exc)
    if _RE_RFC3339_TZ.fullmatch(value) is None:
        raise exc("%s 需完整 RFC3339（含時間與時區 Z 或 ±hh:mm）" % field)
    try:
        dt = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise exc("%s 非合法 RFC3339 日期時間" % field)
    if dt.tzinfo is None:
        raise exc("%s 必須帶時區" % field)
    return value


def _require_rfc3339_utc(field: str, value: Any, exc) -> str:
    # 先驗格式（含尾 Z），再以 datetime 解析確保日期時間真實合法（拒 2026-99-99 等）。
    _require_pattern(field, value, _RE_OCCURRED_AT, exc)
    try:
        datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise exc("%s 非合法 RFC3339 UTC 日期時間" % field)
    return value


def _require_int_min(field: str, value: Any, minimum: int, exc) -> int:
    # 嚴格真 int（R7 全面正規化）：type() is int 拒 bool 與 int 子類（如 AlwaysEqualInt 覆寫 __lt__/__eq__）。
    if type(value) is not int:
        raise exc("%s 必須為真整數（拒 bool/int 子類）" % field)
    if value < minimum:
        raise exc("%s 必須 >= %d" % (field, minimum))
    return value


def _coerce_str(field: str, x: Any, exc) -> str:
    # 全面正規化（R7）：由 str/str 子類取得「正宗 str」（str.__str__ 繞過覆寫之 __str__/__eq__/__len__/__ne__），
    # 之後格式/長度/列舉/範圍驗證與儲存全用這份真 str，杜絕純量子類繞過契約。
    if not isinstance(x, str):
        raise exc("%s 必須為字串" % field)
    return str.__str__(x)


def _coerce_opt_str(field: str, x: Any, exc) -> Optional[str]:
    return None if x is None else _coerce_str(field, x, exc)


def _is_hex64(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _is_strict_hex64(value: Any) -> bool:
    # 嚴格型別：必須是「正宗 str」（非 str 子類），杜絕覆寫 __eq__/__ne__ 之 str 子類騙過比對（R4 Codex Major#1）。
    return type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _require_json_safe(field: str, obj: Any, exc) -> None:
    """只允許 JSON 安全型別（dict/list/str/int/float/bool/None）；拒 bytes/bytearray/set/自訂物件/NaN/Infinity。"""
    if isinstance(obj, bool) or obj is None or isinstance(obj, (str, int)):
        return
    if isinstance(obj, float):
        if not math.isfinite(obj):
            raise exc("%s 含非有限浮點（NaN/Infinity）" % field)
        return
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            if not isinstance(k, str):
                raise exc("%s 的鍵必須為字串" % field)
            _require_json_safe(field, v, exc)
        return
    if isinstance(obj, (list, tuple)):
        for x in obj:
            _require_json_safe(field, x, exc)
        return
    raise exc("%s 含非 JSON 安全型別：%s" % (field, type(obj).__name__))


# ── 遮罩 ─────────────────────────────────────────────────────────
def _normalize_key(key: str) -> str:
    # camelCase→底線拆詞，小寫後把「所有非英數字元」一律轉同一界 _（R3 Codex Major#2：
    # 根治 /、\t、\n、:、; 等任意分隔符繞過，不再只處理 - 空白 .）。
    s = _RE_CAMEL1.sub(r"\1_\2", key)
    s = _RE_CAMEL2.sub(r"\1_\2", s)
    return re.sub(r"[^0-9a-z]+", "_", s.lower())


def _is_allowed_key(key: Any) -> bool:
    # 允許清單：正規化後必須完全命中已知安全欄位名；否則預設遮罩（default-deny）。
    return isinstance(key, str) and _normalize_key(key) in _ALLOWED_KEYS


def mask_detail(detail: Any) -> Any:
    """允許清單式遮罩：預設遮罩所有欄位，僅放行允許清單內之已知安全欄位（遞迴，連子樹亦逐層套用）。
    回傳 JSON 可序列化之純結構（dict/list/scalar）。不修改輸入。

    保證 JSON-safe（R4 Codex Minor）：放行值若為非 JSON 安全純量（bytes/bytearray/set/自訂物件）→ raise；
    與 builder 一致地拒非有限浮點（NaN/Infinity）。被遮罩之值不檢查（整個子樹以 [REDACTED] 取代）。
    """
    if isinstance(detail, Mapping):
        out = {}
        for k, v in detail.items():
            ks = k if isinstance(k, str) else str(k)
            # 預設遮罩；允許鍵才遞迴放行（子層仍逐層套用允許清單，杜絕安全父鍵夾帶敏感子鍵）。
            out[ks] = mask_detail(v) if _is_allowed_key(k) else _REDACTION
        return out
    if isinstance(detail, (list, tuple)):
        return [mask_detail(x) for x in detail]
    # 純量（僅在放行路徑會到達）：保證 JSON-safe。
    if isinstance(detail, bool) or detail is None or isinstance(detail, int):
        return detail
    if isinstance(detail, float):
        if not math.isfinite(detail):
            raise AuditValidationError("mask_detail 不接受非有限浮點（NaN/Infinity）")
        return detail
    if isinstance(detail, str):
        return detail
    raise AuditValidationError("mask_detail 放行值含非 JSON 安全型別：%s" % type(detail).__name__)


# ── 深凍（供條目儲存不可竄改）＋ 純 JSON 轉換 ─────────────────────
def _deep_freeze(obj: Any) -> Any:
    if isinstance(obj, Mapping):
        return MappingProxyType({k: _deep_freeze(v) for k, v in obj.items()})
    if isinstance(obj, (list, tuple)):
        return tuple(_deep_freeze(x) for x in obj)
    return obj


def _to_plain(obj: Any) -> Any:
    if isinstance(obj, Mapping):
        return {k: _to_plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_plain(x) for x in obj]
    return obj


def _canonical(obj: Any) -> str:
    # 嚴格 JSON：allow_nan=False（拒 NaN/Infinity）、無 default=str。
    return json.dumps(_to_plain(obj), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ── 稽核條目（append-only 值物件）＋ hash chain ──────────────────
@dataclass(frozen=True)
class AuditEntry:
    installation_id: str
    tenant_id: str
    actor_id: Optional[str]
    actor_kind: str
    action: str
    resource_type: str
    resource_id: Optional[str]
    occurred_at: str
    prev_hash: Optional[str]
    entry_hash: str
    masked_detail: Mapping


def _hash_payload(prev_hash: Optional[str], installation_id: str, tenant_id: str,
                  actor_id: Optional[str], actor_kind: str, action: str,
                  resource_type: str, resource_id: Optional[str], occurred_at: str,
                  masked_detail: Any) -> str:
    return _sha256_hex(_canonical({
        "prev_hash": prev_hash,
        "installation_id": installation_id,
        "tenant_id": tenant_id,
        "actor_id": actor_id,
        "actor_kind": actor_kind,
        "action": action,
        "resource_type": resource_type,
        "resource_id": resource_id,
        "occurred_at": occurred_at,
        "masked_detail": masked_detail,
    }))


def build_audit_entry(*, prev_hash: Optional[str], installation_id: str, tenant_id: str,
                      action: str, resource_type: str, occurred_at: str,
                      actor_id: Optional[str] = None, actor_kind: str = "principal",
                      resource_id: Optional[str] = None,
                      detail: Optional[Mapping] = None) -> AuditEntry:
    """由前一筆 prev_hash ＋ 本筆欄位建確定性稽核條目。所有 str 輸入先正規化成真 str，detail 物化快照→驗 JSON 安全→遮罩→深凍→入鏈。"""
    # R7 全面正規化：所有 str 輸入先轉正宗 str，之後驗證/儲存全用這份（杜絕 str 子類繞過列舉/格式/長度）。
    installation_id = _coerce_str("installation_id", installation_id, AuditValidationError)
    tenant_id = _coerce_str("tenant_id", tenant_id, AuditValidationError)
    actor_id = _coerce_opt_str("actor_id", actor_id, AuditValidationError)
    actor_kind = _coerce_str("actor_kind", actor_kind, AuditValidationError)
    action = _coerce_str("action", action, AuditValidationError)
    resource_type = _coerce_str("resource_type", resource_type, AuditValidationError)
    resource_id = _coerce_opt_str("resource_id", resource_id, AuditValidationError)
    occurred_at = _coerce_str("occurred_at", occurred_at, AuditValidationError)
    prev_hash = _coerce_opt_str("prev_hash", prev_hash, AuditValidationError)

    _require_uuid("installation_id", installation_id, AuditValidationError)
    _require_uuid("tenant_id", tenant_id, AuditValidationError)
    if actor_id is not None:
        _require_uuid("actor_id", actor_id, AuditValidationError)
    if actor_kind not in ACTOR_KINDS:
        raise AuditValidationError("actor_kind 非列舉 %r" % (ACTOR_KINDS,))
    _require_nonempty_str("action", action, _MAX_ACTION, AuditValidationError)
    _require_nonempty_str("resource_type", resource_type, _MAX_RESOURCE_TYPE, AuditValidationError)
    if resource_id is not None:
        _require_nonempty_str("resource_id", resource_id, _MAX_RESOURCE_ID, AuditValidationError)
    _require_rfc3339_tz("occurred_at", occurred_at, AuditValidationError)
    if prev_hash is not None and not _is_hex64(prev_hash):
        raise AuditValidationError("prev_hash 必須為 None 或 64 字元 hex")
    if detail is None:
        detail = {}
    if not isinstance(detail, Mapping):
        raise AuditValidationError("detail 必須為 mapping")
    # 根因硬化（Wilson 核准）：detail 入口一次性物化成可信快照（_to_plain 僅走訪 Mapping.items() 各一次），
    # 之後驗證、遮罩、入鏈全部只用此快照，杜絕 FlipMap 等「二次走訪回傳不同值」之惡意 Mapping。
    snap = _to_plain(detail)
    _require_json_safe("detail", snap, AuditValidationError)
    masked = mask_detail(snap)
    # 建鏈時 hash 一律以正宗 str 正規化存入（str 子類也轉純 str），確保鏈內全是真 str。
    norm_prev = None if prev_hash is None else str(prev_hash)
    entry_hash = str(_hash_payload(norm_prev, installation_id, tenant_id, actor_id, actor_kind,
                                   action, resource_type, resource_id, occurred_at, masked))
    return AuditEntry(
        installation_id=installation_id, tenant_id=tenant_id, actor_id=actor_id,
        actor_kind=actor_kind, action=action, resource_type=resource_type,
        resource_id=resource_id, occurred_at=occurred_at, prev_hash=norm_prev,
        entry_hash=entry_hash, masked_detail=_deep_freeze(masked),
    )


def compute_chain_commitment(entries: Sequence[AuditEntry],
                             *, genesis_prev_hash: Optional[str] = None) -> dict:
    """計算鏈的可信承諾（供呼叫端持久化到 DB/簽章/WORM 作尾端錨點）：{count, head_prev_hash, tail_hash}。"""
    entries = list(entries)
    return {
        "count": len(entries),
        "head_prev_hash": entries[0].prev_hash if entries else genesis_prev_hash,
        "tail_hash": entries[-1].entry_hash if entries else None,
    }


def verify_chain(entries: Sequence[AuditEntry], *, expected_count: Any = _REQUIRED,
                 expected_tail_hash: Any = _REQUIRED,
                 genesis_prev_hash: Optional[str] = None) -> None:
    """驗證 hash chain：重算每筆 entry_hash＋驗 prev 鏈結，並**強制**比對可信尾端錨點。

    expected_count 與 expected_tail_hash 為必帶（來自 compute_chain_commitment 之已持久化承諾）；
    任一未提供 → AuditChainBroken(AUDIT_CHAIN_ANCHOR_REQUIRED)（fail-closed）。
    有了強制錨點，刪尾（count 不符）與整段一致重算（tail_hash 不符）皆被偵測（R2 Codex Major#1）。
    合法鏈且錨點相符時靜默通過。
    """
    # 強制錨點（R7 全面正規化）：expected_count 必為「真 int」（type() is int，拒 bool/int 子類 AlwaysEqualInt）；
    # expected_tail_hash 與 genesis_prev_hash 必為 None 或「正宗 str 之 64-hex」（拒 __eq__/__ne__ 覆寫之 str 子類/狀態物件）。
    if (expected_count is _REQUIRED or expected_tail_hash is _REQUIRED
            or type(expected_count) is not int
            or not (expected_tail_hash is None or _is_strict_hex64(expected_tail_hash))
            or not (genesis_prev_hash is None or _is_strict_hex64(genesis_prev_hash))):
        raise AuditChainBroken("AUDIT_CHAIN_ANCHOR_REQUIRED",
                               message="verify_chain 需必帶可信錨點：expected_count(真 int)、expected_tail_hash/genesis_prev_hash(None 或正宗 str 之 64-hex)")
    entries = list(entries)
    if len(entries) != expected_count:
        raise AuditChainBroken("AUDIT_CHAIN_COUNT_MISMATCH")
    expected_prev = genesis_prev_hash
    for i, e in enumerate(entries):
        # R8 類別性根治（Wilson 核准）：每筆必須是「正宗 frozen AuditEntry 實例」（type() is AuditEntry，
        # 拒所有 proxy／子類／鴨子型別）。AuditEntry 為凍結 dataclass、欄位不可翻值，一步封死：
        # FlipActionEntry（驗時 read、驗後 DELETE）、ProxyEntry（entry_hash 前讀偽造後讀原值）、任何未來屬性覆寫把戲。
        if type(e) is not AuditEntry:
            raise AuditChainBroken("AUDIT_CHAIN_ENTRY_TYPE", index=i)
        # 治本之外保留欄位級防線：正宗實例仍可能經 dataclasses.replace 注入 str 子類 hash，故續驗型別。
        eh = e.entry_hash
        ph = e.prev_hash
        snap_md = _to_plain(e.masked_detail)
        payload_fields = (ph, e.installation_id, e.tenant_id, e.actor_id, e.actor_kind,
                          e.action, e.resource_type, e.resource_id, e.occurred_at, snap_md)
        # 每筆 entry_hash/prev_hash 須「正宗 str」之 64-hex（type() is str，拒 str 子類覆寫比較偽造中段）。
        if not _is_strict_hex64(eh):
            raise AuditChainBroken("AUDIT_CHAIN_HASH_TYPE", index=i)
        if not (ph is None or _is_strict_hex64(ph)):
            raise AuditChainBroken("AUDIT_CHAIN_PREV_TYPE", index=i)
        if ph != expected_prev:
            raise AuditChainBroken("AUDIT_CHAIN_PREV_MISMATCH", index=i)
        # 重算得真 str，對真 str eh 作受控比較（不受相等覆寫影響）。
        recomputed = _hash_payload(*payload_fields)
        if str.__ne__(recomputed, eh):
            raise AuditChainBroken("AUDIT_CHAIN_HASH_MISMATCH", index=i)
        expected_prev = eh
    actual_tail = expected_prev if entries else None
    # 尾端比對亦用受控比較（actual_tail 為真 str 之 eh；expected_tail_hash 已驗正宗 str/None）。
    if actual_tail is None or expected_tail_hash is None:
        if actual_tail is not expected_tail_hash:
            raise AuditChainBroken("AUDIT_CHAIN_TAIL_MISMATCH")
    elif str.__ne__(actual_tail, expected_tail_hash):
        raise AuditChainBroken("AUDIT_CHAIN_TAIL_MISMATCH")


# ── outbox 事件 envelope（完整對齊凍結 envelope.schema.json）──────
def build_envelope(*, event_id: str, event_type: str, installation_id: str, tenant_id: str,
                   aggregate_type: str, aggregate_id: str, aggregate_version: int,
                   occurred_at: str, trace_id: str, schema_version: int = 1,
                   site_id: Optional[str] = None, payload: Optional[Mapping] = None) -> dict:
    """建符合凍結 EventEnvelope 契約之事件 envelope；完整對齊 schema 規則。event_id 必填（domain 不自產）。"""
    if event_id is None:
        raise OutboxValidationError("event_id 必填（domain 不自產隨機 ID）")
    # R7 全面正規化：所有 str 輸入先轉正宗 str（int 輸入由 _require_int_min 嚴格真 int 把關）。
    event_id = _coerce_str("event_id", event_id, OutboxValidationError)
    event_type = _coerce_str("event_type", event_type, OutboxValidationError)
    installation_id = _coerce_str("installation_id", installation_id, OutboxValidationError)
    tenant_id = _coerce_str("tenant_id", tenant_id, OutboxValidationError)
    site_id = _coerce_opt_str("site_id", site_id, OutboxValidationError)
    aggregate_type = _coerce_str("aggregate_type", aggregate_type, OutboxValidationError)
    aggregate_id = _coerce_str("aggregate_id", aggregate_id, OutboxValidationError)
    occurred_at = _coerce_str("occurred_at", occurred_at, OutboxValidationError)
    trace_id = _coerce_str("trace_id", trace_id, OutboxValidationError)

    _require_pattern("event_id", event_id, _RE_UUID_V7, OutboxValidationError)
    _require_str_len("event_type", event_type, _EVENT_TYPE_MIN, _EVENT_TYPE_MAX, OutboxValidationError)
    _require_pattern("event_type", event_type, _RE_EVENT_TYPE, OutboxValidationError)
    _require_int_min("schema_version", schema_version, 1, OutboxValidationError)
    _require_pattern("installation_id", installation_id, _RE_UUID_ANY, OutboxValidationError)
    _require_pattern("tenant_id", tenant_id, _RE_UUID_ANY, OutboxValidationError)
    if site_id is not None:
        _require_pattern("site_id", site_id, _RE_UUID_ANY, OutboxValidationError)
    _require_pattern("aggregate_type", aggregate_type, _RE_AGGREGATE_TYPE, OutboxValidationError)
    _require_pattern("aggregate_id", aggregate_id, _RE_UUID_ANY, OutboxValidationError)
    _require_int_min("aggregate_version", aggregate_version, 1, OutboxValidationError)
    _require_rfc3339_utc("occurred_at", occurred_at, OutboxValidationError)
    _require_str_len("trace_id", trace_id, _TRACE_MIN, _TRACE_MAX, OutboxValidationError)
    if payload is None:
        payload = {}
    if not isinstance(payload, Mapping):
        raise OutboxValidationError("payload 必須為 JSON 物件（mapping）")
    # 根因硬化（Wilson 核准）：payload 入口一次性物化成快照（_to_plain 僅走訪 Mapping.items() 各一次），
    # 之後驗證與輸出都用同一份快照，杜絕 FlipMap 等「驗證時給安全值、輸出時給 bytes」之二次走訪攻擊。
    payload_snap = _to_plain(payload)
    _require_json_safe("payload", payload_snap, OutboxValidationError)

    return {
        "event_id": event_id,
        "event_type": event_type,
        "schema_version": schema_version,
        "installation_id": installation_id,
        "tenant_id": tenant_id,
        "site_id": site_id,
        "aggregate_type": aggregate_type,
        "aggregate_id": aggregate_id,
        "aggregate_version": aggregate_version,
        "occurred_at": occurred_at,
        "trace_id": trace_id,
        "payload": payload_snap,
    }


__all__ = [
    "ACTOR_KINDS",
    "AuditEntry",
    "AuditValidationError",
    "OutboxValidationError",
    "AuditChainBroken",
    "mask_detail",
    "build_audit_entry",
    "compute_chain_commitment",
    "verify_chain",
    "build_envelope",
]
