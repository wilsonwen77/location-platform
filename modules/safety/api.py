"""safety HTTP 邊界的純輔助（無 fastapi 依賴；供 api-host routes_safety 與測試重用）。

職責：領域/adapter 例外 → (HTTP status, Problem code) 映射（比照 ingestion/positioning，runtime 回 RFC7807
application/problem+json，與 api-host 其餘模組一致）；Idempotency-Key 驗證；SafetyEvent / SafetyEventDetail 視圖組裝。

code 常數對齊 packages/contracts/openapi/safety.yaml 之 x-error-codes（本 slice 不改契約/generated）。
註（殘留）：safety.yaml 錯誤體名義為 ErrorEnvelope，但 api-host 全域（identity 401／observations／positioning）一致採 RFC7807
Problem+json；本 slice 沿 host 慣例、不另造第二種錯誤體。對齊 ErrorEnvelope 屬跨模組契約工作、另案。
"""
from __future__ import annotations

import base64
import binascii
import re
from typing import Any, Dict, List, Optional, Tuple

from .domain import (
    EVENT_TYPES,
    STATUSES,
    AggregateVersionConflict,
    EvidenceInsufficient,
    HumanConfirmationRequired,
    InvalidTransition,
    ValidationError,
    is_uuid,
    validate_timestamp,
)
from modules.authorization.domain import PermissionDenied

HTTP_VALIDATION_FAILED = "VALIDATION_FAILED"
HTTP_TENANT_SCOPE_DENIED = "TENANT_SCOPE_DENIED"
HTTP_SITE_SCOPE_DENIED = "SITE_SCOPE_DENIED"
HTTP_NOT_FOUND = "NOT_FOUND"

_HASH64 = re.compile("^[a-f0-9]{64}$")
PAGE_SIZE = 50


class DuplicateOpenEvent(Exception):
    """同 (tenant,event_type,dedupe_key) 已有未結事件（open-dedupe 23505）→ 409 SOS_IDEMPOTENCY_CONFLICT。"""


class ContextScopeDenied(Exception):
    """RLS/權限情境不足（42501 insufficient_privilege，psycopg2 ProgrammingError）→ 403 TENANT_SCOPE_DENIED。"""


class SiteScopeDenied(Exception):
    """目標資源（如 asset）之 site 不在當前情境＝跨站→ 403 SITE_SCOPE_DENIED。於 application/adapter 邊界成為不變量。"""


class EventNotFound(Exception):
    """事件不存在或不在目前情境；一律用 404 避免洩漏跨範圍資料。"""


class IdempotencyConflict(Exception):
    """同一冪等鍵被拿來送不同內容。"""


# 領域/adapter 例外 → (status, Problem.code)。順序：先特例後泛用（DuplicateOpenEvent 須在泛用 Conflict 之前）。
_EXC_MAP = (
    (PermissionDenied, 403, "PERMISSION_DENIED"),
    (ContextScopeDenied, 403, HTTP_TENANT_SCOPE_DENIED),
    (SiteScopeDenied, 403, HTTP_SITE_SCOPE_DENIED),
    (EventNotFound, 404, HTTP_NOT_FOUND),
    (ValidationError, 400, HTTP_VALIDATION_FAILED),
    (EvidenceInsufficient, 422, "SAFETY_EVENT_EVIDENCE_INSUFFICIENT"),
    (DuplicateOpenEvent, 409, "SOS_IDEMPOTENCY_CONFLICT"),
    (IdempotencyConflict, 409, "IDEMPOTENCY_PAYLOAD_MISMATCH"),
    (HumanConfirmationRequired, 409, "HUMAN_CONFIRMATION_REQUIRED"),
    (InvalidTransition, 409, "SAFETY_EVENT_TRANSITION_INVALID"),
    (AggregateVersionConflict, 412, "AGGREGATE_VERSION_CONFLICT"),
)


def validate_event_type(raw: Optional[str]) -> Optional[str]:
    if raw is None:
        return None
    if raw not in EVENT_TYPES:
        raise ValidationError("event_type 不在列舉: %r" % raw)
    return raw


def validate_status(raw: Optional[str]) -> Optional[str]:
    if raw is None:
        return None
    if raw not in STATUSES:
        raise ValidationError("status 不在列舉: %r" % raw)
    return raw


def encode_cursor(server_received_at: str, event_id: str) -> str:
    """keyset 游標＝base64url("<server_received_at>|<id>")；穩定、不外洩內部結構。"""
    raw = ("%s|%s" % (server_received_at, event_id)).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def decode_cursor(cursor: Optional[str]) -> Optional[Tuple[str, str]]:
    """解游標→(server_received_at, id)；None→None；非法→ValidationError（不靜默略過）。"""
    if cursor is None:
        return None
    if not isinstance(cursor, str) or len(cursor) > 512:
        raise ValidationError("cursor 非法")
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
    except (binascii.Error, ValueError, UnicodeDecodeError):
        raise ValidationError("cursor 非法（無法解碼）")
    parts = raw.split("|", 1)
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValidationError("cursor 非法（結構錯誤）")
    cts, cid = parts[0], parts[1]
    # 語意驗證（Codex R2 Minor）：可 base64 解但內容壞（非 tz-aware 時間/非 UUID）→400、不落到 SQL CAST 500。
    validate_timestamp(cts)
    if not is_uuid(cid):
        raise ValidationError("cursor 非法（id 非 UUID）")
    return cts, cid


def problem_for(exc: Exception) -> Tuple[int, str, str]:
    """映射已知領域/adapter 例外為 (status, code, detail)；未知例外原樣擲出（由 route 外層→500，不靜默吞）。"""
    for cls, status, code in _EXC_MAP:
        if isinstance(exc, cls):
            return status, code, str(exc)
    raise exc


def validate_idempotency_key(raw: Optional[str]) -> str:
    """契約要求 Idempotency-Key header（8..128）；缺或非法→ValidationError（400）。本 slice 不持久化、僅驗存在。"""
    if not isinstance(raw, str) or not (8 <= len(raw) <= 128):
        raise ValidationError("Idempotency-Key header 必填且長度 8..128")
    return raw


def parse_if_match(raw: Optional[str]) -> int:
    """If-Match 必須是雙引號包住的正整數版本，例如 ``"3"``。"""
    if not isinstance(raw, str) or re.fullmatch(r'"[1-9][0-9]*"', raw) is None:
        raise ValidationError('If-Match 必填且格式須為 "版本號"')
    return int(raw[1:-1])


def is_hash64(value: Any) -> bool:
    return isinstance(value, str) and _HASH64.fullmatch(value) is not None


def safety_event_view(row: Dict[str, Any]) -> Dict[str, Any]:
    """組 SafetyEvent 契約欄位（trigger_source 回持久化列舉值，如 auto_rule）。可空欄位省略或 null 依契約。"""
    out: Dict[str, Any] = {
        "id": row["id"],
        "event_type": row["event_type"],
        "trigger_source": row["trigger_source"],
        "severity": row["severity"],
        "status": row["status"],
        "first_detected_at": row["first_detected_at"],
        "server_received_at": row["server_received_at"],
        "aggregate_version": int(row["aggregate_version"]),
    }
    out["engineering_score"] = row.get("engineering_score")
    out["acknowledged_at"] = row.get("acknowledged_at")
    # 聯盟接通對象欄（PLATFORM-EVENT-SUBJECT-REF）：subject_ref(=asset_id)、external_ref(opaque)、floor_id、zone_id。
    # 可空；舊資料回 null，契約新欄 nullable、舊消費端不受影響（相容面）。去敏：external_ref 不解析、平台不存真名。
    out["subject_ref"] = row.get("subject_ref")
    out["external_ref"] = row.get("external_ref")
    out["floor_id"] = row.get("floor_id")
    out["zone_id"] = row.get("zone_id")
    return out


def safety_event_detail_view(row: Dict[str, Any]) -> Dict[str, Any]:
    """SafetyEventDetail＝SafetyEvent＋evidence_summary＋transitions。

    transitions 取自 append-only 人工處理歷史；尚未處理的事件誠實回空陣列，不偽造固定轉移。
    evidence_summary 取自事件列的 jsonb。
    """
    base = safety_event_view(row)
    base["evidence_summary"] = row.get("evidence_summary") or {}
    base["transitions"] = row.get("transitions") or []
    return base


def list_response(items: List[Dict[str, Any]], next_cursor: Optional[str]) -> Dict[str, Any]:
    return {"items": items, "next_cursor": next_cursor}
