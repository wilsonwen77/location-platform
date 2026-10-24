"""handover 領域模型（PLATFORM-T12 第二片：交接 HND 純函式 domain）。純標準庫、無 DB/HTTP。

對齊 execution-spec/07 §8.3、02_資料字典 §6.5/§6.6、09_測試案例 HND-001~006：

§8.3：交接建立時保存位置／歸位快照；接受時「再重算」最新歸位狀態。兩次狀態不同即列 discrepancy，
      不能被後續最新位置覆蓋歷史證據（return_state_snapshot 不可變；重算值另存 recomputed_return_state）。
生命週期（handovers.status）：draft → submitted → accepted／rejected；draft/submitted → cancelled。
- from_user_id 與 to_user_id 不可相同（HND-001）。
- 建立由 from_user；提交保存項目快照（condition_from＋return_state_snapshot），狀態 submitted（HND-002）。
- 只有指定接收者（to_user_id）可接受／拒絕（HND-003）。

接收者確認模型（修 Codex R1 Major#3/#4）：
- 提交時 **只帶** condition_from（交出方宣告）與 return_state_snapshot；**禁止**提交者預填 condition_to／discrepancy_note，
  避免交出方自填掩蓋差異（提交若帶非 None condition_to/note → ValidationError）。
- 接受時由 **接收者** 逐項提供 receipts（condition_to＋可選 discrepancy_note），並 **強制** 傳入 recomputed_return_states
  對每個項目重算最新歸位；domain 比對：
    discrepancy ＝ condition_from != condition_to（狀態不同）
                 OR condition_to ∈ {missing, damaged}
                 OR recomputed_return_state != return_state_snapshot（§8.3 兩次狀態不同）。
  任一 discrepancy 未填 discrepancy_note → HandoverDiscrepancyUnresolved（HND-004）。
  通過則 accepted、accepted_by＝接收者、condition_to 由接收者填入、快照歷史保留、recomputed 另存（HND-005）。
- accepted/rejected/cancelled 後再改 → 拒絕（HND-006）。
樂觀鎖：row_version（對齊 02 §6.5）。

不可偽造之最終一致性硬保證在 DB 持久化邊界（狀態 CHECK＋row_version 樂觀鎖＋unique(handover_id,asset_id)）；
純 domain 以聚合＋終態守衛＋接收者閘＋強制重算擋一般路徑，與 T09A/inventory 同一分層原則。
本模組不含對外發送、ERP 正式寫入與完整排班（PLATFORM-T12 卡禁止項）。

對外錯誤碼（apps/api-host 後續子卡映射，對齊 04_錯誤碼.md）：
    ValidationError→400 VALIDATION_FAILED、HandoverSameUser→400 HANDOVER_SAME_USER、
    HandoverNotRecipient→403 HANDOVER_NOT_RECIPIENT、HandoverDiscrepancyUnresolved→409 HANDOVER_DISCREPANCY_UNRESOLVED、
    HandoverAlreadyFinal→409 HANDOVER_ALREADY_FINAL、InvalidTransition→409、
    AggregateVersionConflict→412 AGGREGATE_VERSION_CONFLICT、HumanConfirmationRequired→409 HUMAN_CONFIRMATION_REQUIRED。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

STATUSES = ("draft", "submitted", "accepted", "rejected", "cancelled")
_TERMINAL = ("accepted", "rejected", "cancelled")
_TRANSITIONS = {
    "draft": ("submitted", "cancelled"),
    "submitted": ("accepted", "rejected", "cancelled"),
    "accepted": (),
    "rejected": (),
    "cancelled": (),
}
CONDITIONS = ("ok", "damaged", "missing", "maintenance", "unknown")
_NOTE_REQUIRED_CONDITIONS = ("missing", "damaged")
RETURN_STATES = ("unknown", "returned", "not_returned", "overdue", "exempt")
ACTOR_KINDS = ("human", "approved_integration")


class ValidationError(Exception):
    """請求結構/值不合法 → 400 VALIDATION_FAILED。"""


class HandoverSameUser(Exception):
    """交出者與接收者相同 → 400 HANDOVER_SAME_USER。"""


class HandoverNotRecipient(Exception):
    """非指定接收者嘗試接受/拒絕 → 403 HANDOVER_NOT_RECIPIENT。"""


class HandoverDiscrepancyUnresolved(Exception):
    """差異（狀態不同／missing/damaged／重算不同）未填說明 → 409 HANDOVER_DISCREPANCY_UNRESOLVED。"""


class HandoverAlreadyFinal(Exception):
    """已接受／拒絕／取消後再變更 → 409 HANDOVER_ALREADY_FINAL。"""


class InvalidTransition(Exception):
    """狀態轉移不合法 → 409。"""


class AggregateVersionConflict(Exception):
    """樂觀鎖版本不符 → 412 AGGREGATE_VERSION_CONFLICT。"""


class HumanConfirmationRequired(Exception):
    """此操作需已於 app 層驗證之授權情境（ActorContext）→ 409 HUMAN_CONFIRMATION_REQUIRED。"""


def is_uuid(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


def _norm_uuid(value: Any, field: str) -> str:
    if not is_uuid(value):
        raise ValidationError("%s 必須是 UUID" % field)
    return str(uuid.UUID(value))


def _parse_ts(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or value.strip() == "":
        raise ValidationError("%s 必須是非空時間字串" % field)
    s = value.strip()
    if len(s) < 11 or s[10] != "T":
        raise ValidationError("%s 須為 RFC3339 date-time、以大寫 'T' 分隔" % field)
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        raise ValidationError("%s 非合法 ISO-8601" % field)
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValidationError("%s 須帶時區" % field)
    return dt


def _require_number(value: Any, field: str, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError("%s 須為數值" % field)
    v = float(value)
    if not (lo <= v <= hi):
        raise ValidationError("%s 須在 %s..%s" % (field, lo, hi))
    return v


@dataclass(frozen=True)
class ActorContext:
    """已於 app 層完成授權驗證的操作者情境；domain 不自行驗權、僅記錄 actor_id。"""
    actor_id: str
    actor_kind: str
    authorization_verified: bool = False


def _is_authorized_actor(actor: Any) -> bool:
    return (
        isinstance(actor, ActorContext)
        and actor.authorization_verified is True
        and actor.actor_kind in ACTOR_KINDS
        and is_uuid(actor.actor_id)
    )


DEFAULT_RETURN_MIN_QUALITY = 50.0


@dataclass(frozen=True)
class PositionSnapshot:
    """接受時用於「真重算」歸位狀態的位置快照（§8.3）。zone_id 可為 None（無位置）。"""
    zone_id: Optional[str]
    quality_score: float
    age_sec: float
    position_id: Optional[str] = None


def _recompute_return_state(home_zone_id: str, position: Optional[PositionSnapshot], evaluated_at: str,
                            due_at: Optional[str], stale_after_sec: float,
                            return_min_quality: float = DEFAULT_RETURN_MIN_QUALITY) -> str:
    """由位置快照「真重算」歸位狀態（§8.1，與 inventory.evaluate_return_state 同規則；接受時用）。

    修 Codex R2 A#3：accept 不再信任呼叫者傳入的狀態字串，改由 domain 以位置快照自算 returned/overdue/
    not_returned/unknown，再與提交快照比對。權威規格＝execution-spec/07 §8.1（inventory 模組亦實作歸位主判定；
    handover 此函式為接受時的同規則重算，兩處同引 §8.1）。
    """
    home = _norm_uuid(home_zone_id, "home_zone_id")
    evaluated_dt = _parse_ts(evaluated_at, "evaluated_at")
    _require_number(stale_after_sec, "stale_after_sec", 0, 10 ** 12)
    _require_number(return_min_quality, "return_min_quality", 0, 100)
    due_dt = _parse_ts(due_at, "due_at") if due_at is not None else None
    if position is not None:
        if not isinstance(position, PositionSnapshot):
            raise ValidationError("position 必須是 PositionSnapshot 或 None")
        _require_number(position.quality_score, "position.quality_score", 0, 100)
        _require_number(position.age_sec, "position.age_sec", 0, 10 ** 12)
        norm_zone = _norm_uuid(position.zone_id, "position.zone_id") if position.zone_id is not None else None
    else:
        norm_zone = None
    # 無合格位置 → unknown（保守，不判 not_returned）。
    if position is None or norm_zone is None \
            or position.quality_score < return_min_quality or position.age_sec > stale_after_sec:
        return "unknown"
    if norm_zone == home:
        return "returned"
    return "overdue" if (due_dt is not None and evaluated_dt >= due_dt) else "not_returned"


@dataclass(frozen=True)
class HandoverItem:
    """handover_items（02 §6.6）。

    提交時由交出方填 condition_from＋return_state_snapshot（＋position_id）；condition_to／discrepancy_note
    保持 None（由接收者於接受時填）。recomputed_return_state＝接受時重算之最新歸位（§8.3，不覆蓋 snapshot）。
    """
    asset_id: str
    condition_from: str
    return_state_snapshot: str
    condition_to: Optional[str] = None
    position_id: Optional[str] = None
    discrepancy_note: Optional[str] = None
    recomputed_return_state: Optional[str] = None


@dataclass(frozen=True)
class Handover:
    """handovers（02 §6.5）＋綁定項目（聚合根）。row_version＝樂觀鎖。"""
    id: str
    code: str
    from_user_id: str
    to_user_id: str
    shift_label: str
    status: str = "draft"
    inventory_session_id: Optional[str] = None
    items: Tuple[HandoverItem, ...] = ()
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    submitted_at: Optional[str] = None
    accepted_at: Optional[str] = None
    rejected_at: Optional[str] = None
    accepted_by: Optional[str] = None
    rejection_reason: Optional[str] = None
    row_version: int = 1


def _validate_submit_item(item: Any) -> HandoverItem:
    """提交項目驗證：只接受 condition_from＋return_state_snapshot；禁止提交者預填 condition_to/note/recomputed。"""
    if not isinstance(item, HandoverItem):
        raise ValidationError("item 必須是 HandoverItem")
    asset_id = _norm_uuid(item.asset_id, "item.asset_id")
    if item.condition_from not in CONDITIONS:
        raise ValidationError("condition_from 不在列舉: %r" % item.condition_from)
    if item.return_state_snapshot not in RETURN_STATES:
        raise ValidationError("return_state_snapshot 不在列舉: %r" % item.return_state_snapshot)
    if item.condition_to is not None:
        raise ValidationError("提交時不得預填 condition_to（由接收者於接受時確認）")
    if item.discrepancy_note is not None:
        raise ValidationError("提交時不得預填 discrepancy_note（由接收者於接受時填）")
    if item.recomputed_return_state is not None:
        raise ValidationError("提交時不得預填 recomputed_return_state（接受時重算）")
    pos = _norm_uuid(item.position_id, "item.position_id") if item.position_id is not None else None
    return HandoverItem(asset_id=asset_id, condition_from=item.condition_from,
                        return_state_snapshot=item.return_state_snapshot, position_id=pos)


def _check_version(handover: Handover, expected_version: int) -> None:
    if not isinstance(expected_version, int) or isinstance(expected_version, bool):
        raise ValidationError("expected_version 必須是整數")
    if expected_version != handover.row_version:
        raise AggregateVersionConflict(
            "版本不符：expected=%s current=%s" % (expected_version, handover.row_version))


def _ensure_mutable(handover: Handover) -> None:
    """已終態（accepted/rejected/cancelled）不可再變更（HND-006）。"""
    if handover.status in _TERMINAL:
        raise HandoverAlreadyFinal("交接已 %s，不可再變更" % handover.status)


def _item_discrepancy(condition_from: str, condition_to: str, snapshot: str, recomputed: str) -> bool:
    """§8.3／HND-004：狀態前後不同、接收狀態為 missing/damaged、或重算歸位與快照不同，即為需說明之差異。"""
    return (condition_from != condition_to
            or condition_to in _NOTE_REQUIRED_CONDITIONS
            or recomputed != snapshot)


def build_handover(handover_id: str, code: str, from_user_id: str, to_user_id: str, shift_label: str,
                   created_at: str, *, inventory_session_id: Optional[str] = None) -> Handover:
    """建立交接單（draft）。from==to → HANDOVER_SAME_USER（HND-001）。"""
    handover_id = _norm_uuid(handover_id, "handover_id")
    if not isinstance(code, str) or not (1 <= len(code) <= 48):
        raise ValidationError("code 須為 1..48 字串")
    from_user_id = _norm_uuid(from_user_id, "from_user_id")
    to_user_id = _norm_uuid(to_user_id, "to_user_id")
    if from_user_id == to_user_id:
        raise HandoverSameUser("交出者與接收者不可相同")
    if not isinstance(shift_label, str) or not (1 <= len(shift_label) <= 80):
        raise ValidationError("shift_label 須為 1..80 字串")
    if inventory_session_id is not None:
        inventory_session_id = _norm_uuid(inventory_session_id, "inventory_session_id")
    _parse_ts(created_at, "created_at")
    return Handover(
        id=handover_id, code=code, from_user_id=from_user_id, to_user_id=to_user_id,
        shift_label=shift_label, status="draft", inventory_session_id=inventory_session_id,
        created_at=created_at, updated_at=created_at, row_version=1,
    )


def submit_handover(handover: Handover, items: Any, submitted_at: str, expected_version: int) -> Handover:
    """提交（draft → submitted）。保存交出方項目快照（§8.3 HND-002）；condition_to 留待接收者填。"""
    if not isinstance(handover, Handover):
        raise ValidationError("handover 必須是 Handover")
    _ensure_mutable(handover)
    if "submitted" not in _TRANSITIONS.get(handover.status, ()):
        raise InvalidTransition("%s → submitted 非合法轉移" % handover.status)
    _check_version(handover, expected_version)
    if not isinstance(items, (list, tuple)) or len(items) == 0:
        raise ValidationError("items 必須是非空陣列")
    seen = set()
    validated: List[HandoverItem] = []
    for it in items:
        v = _validate_submit_item(it)
        if v.asset_id in seen:
            raise ValidationError("items 之 asset_id 不得重複：%s" % v.asset_id)
        seen.add(v.asset_id)
        validated.append(v)
    submitted_dt = _parse_ts(submitted_at, "submitted_at")
    # 生命週期時間先後（修 Codex R3 Minor）：submitted_at 不得早於 created_at。
    if handover.created_at is not None and submitted_dt < _parse_ts(handover.created_at, "created_at"):
        raise ValidationError("submitted_at 不得早於 created_at")
    return replace(handover, status="submitted", items=tuple(validated),
                   submitted_at=submitted_at, updated_at=submitted_at,
                   row_version=handover.row_version + 1)


def accept_handover(handover: Handover, actor: Optional[ActorContext], receipts: Any,
                    recompute_inputs: Any, accepted_at: str, expected_version: int) -> Handover:
    """接受（submitted → accepted）。只有指定接收者可接受（HND-003）；接收者逐項填 condition_to（＋可選 note），

    並由 domain **自行重算** 最新歸位（修 Codex R2 A#3：不信任呼叫者傳入的狀態字串，改由 recompute_inputs 的
    位置快照以 §8.1 自算 returned/overdue/...）。任一 discrepancy（狀態不同／missing/damaged／重算≠提交快照）
    未填 note → HANDOVER_DISCREPANCY_UNRESOLVED（HND-004）。通過→accepted、condition_to 由接收者填、
    snapshot 保留、重算值另存 recomputed_return_state、accepted_by＝接收者（HND-005）。

    receipts：dict{asset_id: {"condition_to": str, "discrepancy_note": Optional[str]}}；須涵蓋全部項目。
    recompute_inputs：dict{asset_id: {"home_zone_id": str, "position": PositionSnapshot|None,
                     "evaluated_at": str, "due_at": Optional[str], "stale_after_sec": float,
                     "return_min_quality": float(optional)}}；須涵蓋全部項目（domain 以此自算、不收現成字串）。
    """
    if not isinstance(handover, Handover):
        raise ValidationError("handover 必須是 Handover")
    _ensure_mutable(handover)
    if "accepted" not in _TRANSITIONS.get(handover.status, ()):
        raise InvalidTransition("%s → accepted 非合法轉移" % handover.status)
    _check_version(handover, expected_version)
    if not _is_authorized_actor(actor):
        raise HumanConfirmationRequired("接受交接需已驗證授權情境（ActorContext）")
    if str(uuid.UUID(actor.actor_id)) != handover.to_user_id:
        raise HandoverNotRecipient("僅指定接收者可接受此交接")
    if not isinstance(receipts, dict):
        raise ValidationError("receipts 必須是 dict{asset_id:{condition_to,discrepancy_note?}}")
    if not isinstance(recompute_inputs, dict):
        raise ValidationError("recompute_inputs 必須是 dict{asset_id:{home_zone_id,position,evaluated_at,...}}")
    asset_ids = {it.asset_id for it in handover.items}
    if {_norm_uuid(k, "receipts key") for k in receipts.keys()} != asset_ids:
        raise ValidationError("receipts 須涵蓋且僅涵蓋本交接全部項目")
    if {_norm_uuid(k, "recompute key") for k in recompute_inputs.keys()} != asset_ids:
        raise ValidationError("recompute_inputs 須涵蓋且僅涵蓋本交接全部項目（強制重算）")

    accepted_dt = _parse_ts(accepted_at, "accepted_at")
    # 生命週期時間先後（修 Codex R2 Minor）：accepted_at 不得早於 submitted_at。
    if handover.submitted_at is not None and accepted_dt < _parse_ts(handover.submitted_at, "submitted_at"):
        raise ValidationError("accepted_at 不得早於 submitted_at")
    norm_receipts = {_norm_uuid(k, "receipts key"): v for k, v in receipts.items()}
    norm_rc = {_norm_uuid(k, "recompute key"): v for k, v in recompute_inputs.items()}
    new_items: List[HandoverItem] = []
    for it in handover.items:
        rc = norm_receipts[it.asset_id]
        if not isinstance(rc, dict):
            raise ValidationError("receipt 須為 dict：%s" % it.asset_id)
        condition_to = rc.get("condition_to")
        if condition_to not in CONDITIONS:
            raise ValidationError("condition_to 不在列舉: %r（資產 %s）" % (condition_to, it.asset_id))
        note = rc.get("discrepancy_note")
        if note is not None and not isinstance(note, str):
            raise ValidationError("discrepancy_note 須為字串或省略")
        # domain 自行重算（§8.1）——不收呼叫者現成狀態字串，且評估時間一律綁 accepted_at
        # （修 Codex R3 Major#1：不信任呼叫者傳入較早的 evaluated_at 躲逾期）。
        ri = norm_rc[it.asset_id]
        if not isinstance(ri, dict):
            raise ValidationError("recompute_inputs 項須為 dict：%s" % it.asset_id)
        if ri.get("evaluated_at") is not None:
            raise ValidationError(
                "recompute_inputs 不得傳 evaluated_at（接受時重算一律以 accepted_at 為基準）：%s" % it.asset_id)
        recomputed = _recompute_return_state(
            ri.get("home_zone_id"), ri.get("position"), accepted_at,
            ri.get("due_at"), ri.get("stale_after_sec"),
            ri.get("return_min_quality", DEFAULT_RETURN_MIN_QUALITY))
        if _item_discrepancy(it.condition_from, condition_to, it.return_state_snapshot, recomputed):
            if note is None or note.strip() == "":
                raise HandoverDiscrepancyUnresolved(
                    "資產 %s 有差異（from=%s to=%s 快照=%s 重算=%s）未填說明，不可接受"
                    % (it.asset_id, it.condition_from, condition_to, it.return_state_snapshot, recomputed))
        new_items.append(replace(it, condition_to=condition_to, discrepancy_note=note,
                                 recomputed_return_state=recomputed))
    return replace(handover, status="accepted", items=tuple(new_items), accepted_at=accepted_at,
                   updated_at=accepted_at, accepted_by=handover.to_user_id,
                   row_version=handover.row_version + 1)


def reject_handover(handover: Handover, actor: Optional[ActorContext], reason: str, rejected_at: str,
                    expected_version: int) -> Handover:
    """拒絕（submitted → rejected）。rejection_reason 必填（02 §6.5）。只有指定接收者可拒絕。"""
    if not isinstance(handover, Handover):
        raise ValidationError("handover 必須是 Handover")
    _ensure_mutable(handover)
    if "rejected" not in _TRANSITIONS.get(handover.status, ()):
        raise InvalidTransition("%s → rejected 非合法轉移" % handover.status)
    _check_version(handover, expected_version)
    if not _is_authorized_actor(actor):
        raise HumanConfirmationRequired("拒絕交接需已驗證授權情境（ActorContext）")
    if str(uuid.UUID(actor.actor_id)) != handover.to_user_id:
        raise HandoverNotRecipient("僅指定接收者可拒絕此交接")
    if not isinstance(reason, str) or reason.strip() == "":
        raise ValidationError("rejection_reason 必填")
    rejected_dt = _parse_ts(rejected_at, "rejected_at")
    # 生命週期時間先後（修 Codex R2 Minor）：rejected_at 不得早於 submitted_at。
    if handover.submitted_at is not None and rejected_dt < _parse_ts(handover.submitted_at, "submitted_at"):
        raise ValidationError("rejected_at 不得早於 submitted_at")
    return replace(handover, status="rejected", rejected_at=rejected_at, updated_at=rejected_at,
                   rejection_reason=reason, row_version=handover.row_version + 1)


def cancel_handover(handover: Handover, cancelled_at: str, expected_version: int) -> Handover:
    """取消（draft/submitted → cancelled）。終態不可取消。"""
    if not isinstance(handover, Handover):
        raise ValidationError("handover 必須是 Handover")
    _ensure_mutable(handover)
    if "cancelled" not in _TRANSITIONS.get(handover.status, ()):
        raise InvalidTransition("%s → cancelled 非合法轉移" % handover.status)
    _check_version(handover, expected_version)
    _parse_ts(cancelled_at, "cancelled_at")
    return replace(handover, status="cancelled", updated_at=cancelled_at,
                   row_version=handover.row_version + 1)
