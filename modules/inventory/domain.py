"""inventory 領域模型（PLATFORM-T12 第一片：歸位 RET＋清點 INV 純函式 domain）。純標準庫、無 DB/HTTP。

對齊 execution-spec/07_定位演算法規格 §8.1/§8.2 與 02_資料字典 §6.2–6.4、09_測試案例 RET/INV。

歸位（§8.1 asset_return_states）：
    returned = latest.zone_id == home_zone AND quality_score >= return_min_quality(default 50) AND age <= stale_after_sec
    無合格位置 → unknown（不可判 not_returned／missing，保守）；
    合格且確定不在 home zone：到期（evaluated_at >= due_at）→ overdue；未到期 → not_returned。
    exempt 由人工核准設定（維修／借出／主管核准），不由評估產生。

清點（§8.2 inventory_sessions/inventory_items）：
    present/misplaced/unlocated 由凍結 cutoff 位置分類；missing 僅覆核者由 unlocated 改；exempt＝核准。
    session 生命週期：draft → running → review → completed；任一非終態 → cancelled。
    空 scope 代表全站點但需二次確認；cutoff 不得在未來；尚有 pending 項目不得結案。

聚合根原則（修 Codex R1 Major#1/#2）：
    InventorySession 持有「自己的」項目集合（items）與「自己的」status；complete/review/classify 皆依據
    session 本身的 items／status 判定，不信任呼叫者另外傳入的項目子集或 status 字串——
    避免「傳空陣列繞過 pending 檢查」與「謊報 status 繞過完成後不可改」。
    真正不可偽造之最終一致性硬保證仍在 DB 持久化邊界（狀態 CHECK＋唯一約束＋version），與 T09A 同分層；
    本層以聚合根＋終態守衛擋一般路徑。

本模組只含內部判定（純函式），不含對外發送、ERP 正式寫入與完整排班（PLATFORM-T12 卡禁止項）。

對外錯誤碼（apps/api-host 後續子卡映射，對齊 04_錯誤碼.md）：
    ValidationError→400 VALIDATION_FAILED、
    InventoryScopeEmptyConfirmationRequired→422 INVENTORY_SCOPE_EMPTY_CONFIRMATION_REQUIRED、
    InventoryCutoffInFuture→400 INVENTORY_CUTOFF_IN_FUTURE、
    InventoryAlreadyRunning→409 INVENTORY_ALREADY_RUNNING、
    InventoryItemsPending→409 INVENTORY_ITEMS_PENDING、
    InvalidTransition→409（session/item 非法轉移或完成後再改）、
    HumanConfirmationRequired→409 HUMAN_CONFIRMATION_REQUIRED（start/complete/review 需已驗證授權情境）。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any, List, Optional, Tuple

RETURN_STATES = ("unknown", "returned", "not_returned", "overdue", "exempt")
ITEM_RESULTS = ("pending", "present", "missing", "misplaced", "unlocated", "exempt")
SESSION_STATUSES = ("draft", "running", "review", "completed", "cancelled")
_SESSION_OPEN = ("draft", "running", "review")
_SESSION_TERMINAL = ("completed", "cancelled")
_SESSION_TRANSITIONS = {
    "draft": ("running", "cancelled"),
    "running": ("review", "completed", "cancelled"),
    "review": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}
# 清點分類/覆核可進行之狀態（session 已啟動、未終結）。
_CLASSIFY_STATUSES = ("running", "review")
_REVIEWABLE_FROM = ("unlocated",)
_REVIEWABLE_TO = ("missing", "exempt")
ACTOR_KINDS = ("human", "approved_integration")

DEFAULT_RETURN_MIN_QUALITY = 50.0


class ValidationError(Exception):
    """請求結構/值不合法 → 400 VALIDATION_FAILED。"""


class InventoryScopeEmptyConfirmationRequired(Exception):
    """空 scope 代表全站點、缺二次確認 → 422 INVENTORY_SCOPE_EMPTY_CONFIRMATION_REQUIRED。"""


class InventoryCutoffInFuture(Exception):
    """cutoff 在未來 → 400 INVENTORY_CUTOFF_IN_FUTURE。"""


class InventoryAlreadyRunning(Exception):
    """重複啟動清點 → 409 INVENTORY_ALREADY_RUNNING。"""


class InventoryItemsPending(Exception):
    """尚有未覆核 pending 項目卻結案 → 409 INVENTORY_ITEMS_PENDING。"""


class InvalidTransition(Exception):
    """session/item 狀態轉移不合法或完成後再改 → 409。"""


class HumanConfirmationRequired(Exception):
    """此操作需已於 app 層驗證之授權情境（ActorContext）→ 409 HUMAN_CONFIRMATION_REQUIRED。"""


class AggregateVersionConflict(Exception):
    """寫入時版本已被其他操作者更新，要求重新讀取後再提交。"""


def is_uuid(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


def _norm_uuid(value: Any, field: str) -> str:
    """驗證並正規化為小寫標準 UUID 字串（修 Minor：大小寫/格式差異需正規化後比較）。"""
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


# ──────────────────────────── 位置快照與驗證 ────────────────────────────

@dataclass(frozen=True)
class PositionSnapshot:
    """用於歸位/清點判定的最新位置快照（截止/評估時凍結）。

    observed_at＝該位置之實際觀測時間（RFC3339）；清點分類時以此 vs session.cutoff_at 綁定截止窗口
    （§8.2「截止時間前窗口內」）。歸位評估以 age_sec 判新鮮度，可不帶 observed_at。
    """
    zone_id: Optional[str]
    quality_score: float
    age_sec: float
    position_id: Optional[str] = None
    observed_at: Optional[str] = None


def _validate_position(position: Any) -> Optional[str]:
    """驗證位置快照欄位（品質 0..100、age≥0、UUID）；回傳正規化後的 zone_id（或 None）。

    修 Codex R1 Minor：清點分類先前未驗位置品質/年齡/UUID，age_sec=-1 等非法值被誤判 present。
    """
    if position is None:
        return None
    if not isinstance(position, PositionSnapshot):
        raise ValidationError("position 必須是 PositionSnapshot 或 None")
    _require_number(position.quality_score, "position.quality_score", 0, 100)
    _require_number(position.age_sec, "position.age_sec", 0, 10 ** 12)
    if position.position_id is not None:
        _norm_uuid(position.position_id, "position.position_id")
    return _norm_uuid(position.zone_id, "position.zone_id") if position.zone_id is not None else None


def _qualified(position: Optional[PositionSnapshot], norm_zone: Optional[str], min_quality: float,
               stale_after_sec: float) -> Tuple[bool, str]:
    """合格位置：有位置且有分區、品質達門檻、未超時。回 (qualified, reason_if_not)。"""
    if position is None:
        return False, "no_position"
    if norm_zone is None:
        return False, "no_zone"
    if position.quality_score < min_quality:
        return False, "quality_below_threshold"
    if position.age_sec > stale_after_sec:
        return False, "position_stale"
    return True, ""


# ──────────────────────────── 歸位（§8.1） ────────────────────────────

@dataclass(frozen=True)
class ReturnEvaluation:
    """asset_return_states 評估結果（§8.1）。"""
    asset_id: str
    expected_zone_id: str
    state: str
    reason_code: str
    evaluated_at: str
    last_position_id: Optional[str] = None
    due_at: Optional[str] = None


def evaluate_return_state(asset_id: str, expected_zone_id: str, position: Optional[PositionSnapshot],
                          evaluated_at: str, *, stale_after_sec: float, due_at: Optional[str] = None,
                          return_min_quality: float = DEFAULT_RETURN_MIN_QUALITY) -> ReturnEvaluation:
    """評估資產歸位狀態（§8.1，純函式、確定性）。

    無合格位置 → unknown（不可判 not_returned／missing）；合格且在 home zone → returned；
    確定不在 home zone：到期（evaluated_at >= due_at）→ overdue、未到期 → not_returned。
    zone 比較一律以正規化 UUID 進行（修 Minor：大小寫差異）。
    """
    asset_id = _norm_uuid(asset_id, "asset_id")
    expected_zone_id = _norm_uuid(expected_zone_id, "expected_zone_id")
    evaluated_dt = _parse_ts(evaluated_at, "evaluated_at")
    _require_number(stale_after_sec, "stale_after_sec", 0, 10 ** 12)
    _require_number(return_min_quality, "return_min_quality", 0, 100)
    due_dt: Optional[datetime] = _parse_ts(due_at, "due_at") if due_at is not None else None
    norm_zone = _validate_position(position)
    last_position_id = position.position_id if position is not None else None

    ok, bad_reason = _qualified(position, norm_zone, return_min_quality, stale_after_sec)
    if not ok:
        state, reason = "unknown", bad_reason
    elif norm_zone == expected_zone_id:
        state, reason = "returned", "in_home_zone"
    else:
        # 合格位置、確定不在 home zone。到期含等於（evaluated_at >= due_at → overdue）。
        past_due = due_dt is not None and evaluated_dt >= due_dt
        state = "overdue" if past_due else "not_returned"
        reason = "outside_home_zone_overdue" if past_due else "outside_home_zone"
    return ReturnEvaluation(
        asset_id=asset_id, expected_zone_id=expected_zone_id, state=state, reason_code=reason,
        evaluated_at=evaluated_at, last_position_id=last_position_id, due_at=due_at,
    )


# ──────────────────────────── 清點（§8.2） ────────────────────────────

@dataclass(frozen=True)
class InventoryItem:
    """inventory_items（02 §6.4）。result 預設 pending；分類/覆核後填入。"""
    asset_id: str
    expected_zone_id: Optional[str]
    result: str = "pending"
    observed_zone_id: Optional[str] = None
    evidence_position_id: Optional[str] = None
    reviewed_by: Optional[str] = None
    reviewed_at: Optional[str] = None
    note: Optional[str] = None


@dataclass(frozen=True)
class InventorySession:
    """inventory_sessions（02 §6.3）＋其綁定項目集合（聚合根）。scope_zone_ids 空＝全站點（需二次確認）。"""
    id: str
    code: str
    scope_zone_ids: Tuple[str, ...]
    cutoff_at: str
    status: str = "draft"
    items: Tuple[InventoryItem, ...] = ()
    created_at: Optional[str] = None
    started_by: Optional[str] = None
    started_at: Optional[str] = None
    completed_by: Optional[str] = None
    completed_at: Optional[str] = None
    row_version: int = 1


def _build_items(active_assets: Any) -> Tuple[InventoryItem, ...]:
    """由「範圍內 active assets」建立 pending 項目（INV-001）。active_assets：序列 (asset_id, expected_zone_id)。"""
    if not isinstance(active_assets, (list, tuple)):
        raise ValidationError("active_assets 必須是陣列")
    items: List[InventoryItem] = []
    seen = set()
    for a in active_assets:
        if not isinstance(a, (list, tuple)) or len(a) != 2:
            raise ValidationError("active_assets 每項須為 (asset_id, expected_zone_id)")
        asset_id = _norm_uuid(a[0], "asset_id")
        expected_zone_id = _norm_uuid(a[1], "expected_zone_id")
        if asset_id in seen:
            raise ValidationError("active_assets 之 asset_id 不得重複：%s" % asset_id)
        seen.add(asset_id)
        items.append(InventoryItem(asset_id=asset_id, expected_zone_id=expected_zone_id, result="pending"))
    return tuple(items)


def create_inventory_session(session_id: str, code: str, scope_zone_ids: Any, cutoff_at: str,
                             created_at: str, active_assets: Any = (), *,
                             empty_scope_confirmed: bool = False) -> InventorySession:
    """建立清點 session（draft），並綁定範圍內 active assets 為 pending 項目（INV-001）。

    空 scope 需二次確認（INV-002）；cutoff 不得在未來。項目集合自此綁定於 session（聚合根）。
    """
    session_id = _norm_uuid(session_id, "session_id")
    if not isinstance(code, str) or not (1 <= len(code) <= 48):
        raise ValidationError("code 須為 1..48 字串")
    if not isinstance(scope_zone_ids, (list, tuple)):
        raise ValidationError("scope_zone_ids 必須是陣列")
    zones = tuple(_norm_uuid(z, "scope_zone_ids[]") for z in scope_zone_ids)
    if len(set(zones)) != len(zones):
        raise ValidationError("scope_zone_ids 不得重複")
    cutoff_dt = _parse_ts(cutoff_at, "cutoff_at")
    created_dt = _parse_ts(created_at, "created_at")
    if len(zones) == 0 and empty_scope_confirmed is not True:
        raise InventoryScopeEmptyConfirmationRequired(
            "空 scope 代表全站點清點，需二次確認（empty_scope_confirmed=True）")
    if cutoff_dt > created_dt:
        raise InventoryCutoffInFuture("cutoff_at 不得在未來（晚於 created_at）")
    items = _build_items(active_assets)
    return InventorySession(
        id=session_id, code=code, scope_zone_ids=zones, cutoff_at=cutoff_at,
        status="draft", items=items, created_at=created_at,
    )


def _classify_result(expected_zone_id: Optional[str], position: Optional[PositionSnapshot],
                     cutoff_at: str, min_quality: float,
                     stale_after_sec: float) -> Tuple[str, Optional[str], Optional[str]]:
    """以凍結 cutoff 位置分類（§8.2「截止時間前窗口內」）：回 (result, observed_zone_id, evidence_position_id)。

    合格位置須：有分區、品質達門檻、且 observed_at 落在截止前窗口 [cutoff_at - stale_after_sec, cutoff_at]。
    截止後（observed > cutoff）或過舊（observed < cutoff - stale）皆不採計 → unlocated（修 Codex R3 Major#2：
    兩條分類路徑都強制窗口、不只檢查上界）。
    """
    _require_number(min_quality, "min_quality", 0, 100)
    _require_number(stale_after_sec, "stale_after_sec", 0, 10 ** 12)
    norm_zone = _validate_position(position)
    cutoff_dt = _parse_ts(cutoff_at, "cutoff_at")
    # 無位置/無分區/品質不足 → unlocated。
    if position is None or norm_zone is None or position.quality_score < min_quality:
        return "unlocated", None, None
    # 截止前窗口（§8.2）：observed_at 必填且須落在 [cutoff - stale, cutoff]。
    if position.observed_at is None:
        raise ValidationError("清點分類之 position 須帶 observed_at（以綁 cutoff 截止窗口）")
    observed_dt = _parse_ts(position.observed_at, "position.observed_at")
    window_start = cutoff_dt - timedelta(seconds=float(stale_after_sec))
    if observed_dt > cutoff_dt or observed_dt < window_start:
        # 截止後、或早於截止窗口（相對 cutoff 過舊）→ 不採計。
        return "unlocated", None, None
    exp = _norm_uuid(expected_zone_id, "expected_zone_id") if expected_zone_id is not None else None
    result = "present" if norm_zone == exp else "misplaced"
    return result, norm_zone, position.position_id


def classify_inventory_item(item: InventoryItem, position: Optional[PositionSnapshot], *,
                            cutoff_at: str, min_quality: float = DEFAULT_RETURN_MIN_QUALITY,
                            stale_after_sec: float) -> InventoryItem:
    """純函式項目分類（§8.2 INV-003）：present/misplaced/unlocated。

    cutoff_at 必填（修 Codex R3 Major#2）：公開分類路徑亦強制「截止前窗口」，位置須帶 observed_at，
    且 observed_at ∈ [cutoff_at - stale_after_sec, cutoff_at] 才可判 present/misplaced；窗口外 → unlocated。
    """
    if not isinstance(item, InventoryItem):
        raise ValidationError("item 必須是 InventoryItem")
    result, observed, evid = _classify_result(item.expected_zone_id, position, cutoff_at,
                                               min_quality, stale_after_sec)
    return replace(item, result=result, observed_zone_id=observed, evidence_position_id=evid)


def _find_item_index(session: InventorySession, asset_id: str) -> int:
    norm = _norm_uuid(asset_id, "asset_id")
    for idx, it in enumerate(session.items):
        if it.asset_id == norm:
            return idx
    raise ValidationError("asset_id 不屬本 session：%s" % norm)


def _replace_session_item(session: InventorySession, idx: int, new_item: InventoryItem) -> InventorySession:
    items = list(session.items)
    items[idx] = new_item
    return replace(session, items=tuple(items))


def classify_session_item(session: InventorySession, asset_id: str, position: Optional[PositionSnapshot], *,
                          min_quality: float = DEFAULT_RETURN_MIN_QUALITY,
                          stale_after_sec: float) -> InventorySession:
    """在 session 內分類指定項目（依 session 自身狀態；修 Major#1/#2 之聚合綁定）。

    cutoff 綁定（修 Codex R2 A#4/INV-003）：清點以 session.cutoff_at 凍結截止；位置須帶 observed_at，
    且 observed_at 必須 <= cutoff_at 才採計（§8.2「截止時間前窗口內」）；cutoff 之後的位置不採計，
    判 unlocated（不得以截止後位置判 present/misplaced）。
    """
    if not isinstance(session, InventorySession):
        raise ValidationError("session 必須是 InventorySession")
    if session.status not in _CLASSIFY_STATUSES:
        raise InvalidTransition("session 狀態 %s 不可分類（需 running/review）" % session.status)
    idx = _find_item_index(session, asset_id)
    # cutoff 綁定一律交由 classify_inventory_item 以 session.cutoff_at 強制「截止前窗口」（修 Codex R3 Major#2）。
    new_item = classify_inventory_item(session.items[idx], position, cutoff_at=session.cutoff_at,
                                       min_quality=min_quality, stale_after_sec=stale_after_sec)
    return _replace_session_item(session, idx, new_item)


def review_session_item(session: InventorySession, asset_id: str, new_result: str,
                        reviewer: Optional[ActorContext], note: str, reviewed_at: str) -> InventorySession:
    """覆核（§8.2 INV-005）：依 session 自身 status 判定（不信任外傳字串）。

    只能把 unlocated 改為 missing／exempt，需覆核者＋note；session 已終態則不可改（完成後不可改）。
    """
    if not isinstance(session, InventorySession):
        raise ValidationError("session 必須是 InventorySession")
    # 單一 operative 守衛：僅 running/review 可覆核；draft/completed/cancelled 皆擋（含「完成後不可改」）。
    if session.status not in _CLASSIFY_STATUSES:
        raise InvalidTransition("session 狀態 %s 不可覆核（需 running/review；完成/取消後不可改）" % session.status)
    idx = _find_item_index(session, asset_id)
    item = session.items[idx]
    if item.result not in _REVIEWABLE_FROM:
        raise InvalidTransition("只能覆核 unlocated 項目（現為 %s）" % item.result)
    if new_result not in _REVIEWABLE_TO:
        raise InvalidTransition("覆核目標只能是 missing／exempt（給定 %s）" % new_result)
    if not _is_authorized_actor(reviewer):
        raise HumanConfirmationRequired("覆核需已驗證授權情境（ActorContext）")
    if not isinstance(note, str) or note.strip() == "":
        raise ValidationError("覆核需 note（現場檢查說明；missing/exempt 必填）")
    _parse_ts(reviewed_at, "reviewed_at")
    new_item = replace(item, result=new_result, reviewed_by=str(uuid.UUID(reviewer.actor_id)),
                       reviewed_at=reviewed_at, note=note)
    return _replace_session_item(session, idx, new_item)


def start_inventory_session(session: InventorySession, actor: Optional[ActorContext],
                            started_at: str) -> InventorySession:
    """啟動清點（draft → running）。重複啟動（非 draft）→ INVENTORY_ALREADY_RUNNING。"""
    if not isinstance(session, InventorySession):
        raise ValidationError("session 必須是 InventorySession")
    if session.status != "draft":
        raise InventoryAlreadyRunning("清點已啟動/非 draft（現為 %s）" % session.status)
    if not _is_authorized_actor(actor):
        raise HumanConfirmationRequired("啟動清點需已驗證授權情境（ActorContext）")
    started_dt = _parse_ts(started_at, "started_at")
    # 生命週期時間先後（修 Codex R2 Minor）：started_at 不得早於 created_at。
    if session.created_at is not None and started_dt < _parse_ts(session.created_at, "created_at"):
        raise ValidationError("started_at 不得早於 created_at")
    return replace(session, status="running", started_by=str(uuid.UUID(actor.actor_id)),
                   started_at=started_at)


def to_review(session: InventorySession) -> InventorySession:
    """running → review（進入覆核階段）。"""
    if not isinstance(session, InventorySession):
        raise ValidationError("session 必須是 InventorySession")
    if "review" not in _SESSION_TRANSITIONS.get(session.status, ()):
        raise InvalidTransition("%s → review 非合法轉移" % session.status)
    return replace(session, status="review")


def complete_inventory_session(session: InventorySession, actor: Optional[ActorContext],
                               completed_at: str) -> InventorySession:
    """結案（running/review → completed）。依 session 自身項目集合檢查（修 Major#1：不信任外傳子集）。

    session.items 任一 result==pending → INVENTORY_ITEMS_PENDING。
    """
    if not isinstance(session, InventorySession):
        raise ValidationError("session 必須是 InventorySession")
    if "completed" not in _SESSION_TRANSITIONS.get(session.status, ()):
        raise InvalidTransition("%s → completed 非合法轉移" % session.status)
    if not _is_authorized_actor(actor):
        raise HumanConfirmationRequired("結案需已驗證授權情境（ActorContext）")
    pending = [it.asset_id for it in session.items if it.result == "pending"]
    if pending:
        raise InventoryItemsPending("尚有未覆核 pending 項目 %d 筆，不得結案" % len(pending))
    completed_dt = _parse_ts(completed_at, "completed_at")
    # 生命週期時間先後（修 Codex R2 Minor）：completed_at 不得早於 started_at。
    if session.started_at is not None and completed_dt < _parse_ts(session.started_at, "started_at"):
        raise ValidationError("completed_at 不得早於 started_at")
    return replace(session, status="completed", completed_by=str(uuid.UUID(actor.actor_id)),
                   completed_at=completed_at)


def cancel_inventory_session(session: InventorySession) -> InventorySession:
    """取消（任一非終態 → cancelled）。終態不可再轉。"""
    if not isinstance(session, InventorySession):
        raise ValidationError("session 必須是 InventorySession")
    if "cancelled" not in _SESSION_TRANSITIONS.get(session.status, ()):
        raise InvalidTransition("%s → cancelled 非合法轉移" % session.status)
    return replace(session, status="cancelled")
