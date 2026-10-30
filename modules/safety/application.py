"""safety 應用層用例（PLATFORM-T09B slice 2/3）。

對外用例（經 api-host routes_safety 掛載）：
1. create_sos_event：收 CreateSosRequest → domain.build_event('sos',…, status=open, v1) → store.insert_open_event
   → 回 SosServerReceipt（server_receipt_id 記憶體生成、human_acknowledged 恆 false）。
   **只建立一筆 open 事件**；建立動作本身不觸發狀態轉移或外部通知。
2. list_safety_events：列出當前情境（RLS）內事件。
3. get_safety_event：單一事件詳情。
4. apply_safety_event_action：接案、開始處理、人工分類與結案；絕不對外發送或替真人做安全決策。

授權與承重：tenant/site 隔離＝0005 FORCE RLS（真機 adapter 在已注入情境連線執行）。本層不接受、不讀取任何租戶識別；一切經情境與 RLS。
event_id＝client_event_id（§9.3 穩定事件 ID 由觸發端給；domain 確定性），dedupe_key 亦用 client_event_id。
SOS 冪等（blueprint/08 SAFE-SOS-001/002）：同 client_event_id＋**同** payload_hash 重送→回原 server receipt（冪等重放、非 409、DB 不新增列）；
同 client_event_id＋**異** payload_hash→409 SOS_IDEMPOTENCY_CONFLICT。payload_hash/server_receipt_id 存 evidence_summary 以供比對。
"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from . import api
from modules.authorization.application import require_capability
from modules.authorization.domain import PermissionDenied
from .domain import CONFIRM_CLASSIFICATIONS, ValidationError, build_event, is_uuid
from .geofence import GeofenceParams, GeofenceState, evaluate_geofence
from .dispatch import DispatchState, evaluate_dispatch
from .ports import SafetyEventStore

# SOS 由觸發端直接送、無 rule profile 評估：給確定性常數規則版本（schema varchar(32)）。
SOS_RULE_VERSION = "sos-manual-v1"
_HASH64 = "^[a-f0-9]{64}$"


@dataclass(frozen=True)
class SosServerReceipt:
    sos_event_id: str
    server_receipt_id: str
    server_received_at: str
    aggregate_version: int
    human_acknowledged: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "sos_event_id": self.sos_event_id,
            "server_receipt_id": self.server_receipt_id,
            "server_received_at": self.server_received_at,
            "human_acknowledged": self.human_acknowledged,
            "aggregate_version": self.aggregate_version,
        }


def _validate_payload_hash(value: Any) -> None:
    import re
    # fullmatch（非 match）：match+$ 會放行「64 hex＋尾換行」/65 字元（Codex R4 Minor#1）；fullmatch 嚴格全等。
    if not isinstance(value, str) or re.fullmatch("[a-f0-9]{64}", value) is None:
        raise ValidationError("payload_hash 須為 64 位小寫 hex")


def create_sos_event(store: SafetyEventStore, body: Dict[str, Any], *, principal_id: str) -> SosServerReceipt:
    """建立一筆 open SOS 事件。非法輸入→ValidationError（400）；device/asset 不在 site 情境→SiteScopeDenied（403，
    application 邊界不變量、內部直呼亦擋）；SAFE-SOS 冪等（同 hash 重放回原 receipt／異 hash 409）。
    只 INSERT 一列、不觸發任何對外/升級/轉移。"""
    if not isinstance(body, dict):
        raise ValidationError("request body 必須是物件")
    allowed = {"client_event_id", "device_id", "asset_id", "trigger_source",
               "triggered_at", "position_snapshot", "payload_hash", "simulated",
               # 聯盟接通對象欄（PLATFORM-EVENT-SUBJECT-REF）：由來源（positioning/ingestion 的 asset/binding）推得、選配。
               "external_ref", "floor_id", "zone_id"}
    extra = set(body.keys()) - allowed
    if extra:
        raise ValidationError("不允許的欄位: %s" % ",".join(sorted(extra)))
    client_event_id = body.get("client_event_id")
    device_id = body.get("device_id")
    trigger_source = body.get("trigger_source")
    triggered_at = body.get("triggered_at")
    payload_hash = body.get("payload_hash")
    asset_id = body.get("asset_id")
    external_ref = body.get("external_ref")
    floor_id = body.get("floor_id")
    zone_id = body.get("zone_id")
    simulated = body.get("simulated", False)
    if not is_uuid(client_event_id):
        raise ValidationError("client_event_id 必填且須為 UUID")
    if not isinstance(simulated, bool):
        raise ValidationError("simulated 必須是 boolean")
    _validate_payload_hash(payload_hash)
    # position_snapshot：契約為 object|null；非法型別→400（Codex R3 Minor：不得驗型後靜默吞）。本 slice 不落庫快照內容。
    position_snapshot = body.get("position_snapshot")
    if position_snapshot is not None and not isinstance(position_snapshot, dict):
        raise ValidationError("position_snapshot 必須是物件或 null")
    # domain 驗 device_id/asset_id/trigger_source(API 值)/triggered_at（uuid/列舉/時間→400）；auto_fall→auto_rule；
    # event_id=dedupe_key=client_event_id（確定性）。SOS 無證據覆蓋要求。
    event = build_event(
        "sos", trigger_source, device_id, dedupe_key=client_event_id,
        detected_at=triggered_at, rule_version=SOS_RULE_VERSION,
        event_id=client_event_id, asset_id=asset_id,
        external_ref=external_ref, floor_id=floor_id, zone_id=zone_id,
    )
    # device/asset site-scope 不變量（Codex R3 asset／R4 device）：下沉至 application 邊界、route 不再單獨把關；
    # 內部直呼亦擋跨站 device/asset（RLS 只隔租戶）。build_event 已驗 uuid（400）；此處純 scope（403）。
    if not store.device_in_scope(event.device_id):
        raise api.SiteScopeDenied("device 不在當前情境")
    if event.asset_id is not None and not store.asset_in_scope(event.asset_id):
        raise api.SiteScopeDenied("asset 不在當前 site 情境")
    # 聯盟接通對象 floor/zone 同受 site-scope（與 asset 一致）：跨站/跨租戶（RLS 不可見）→403，不洩漏。
    # DB 層另有 tenant-composite FK（0021）防繞；此處為 app 邊界的 403 語意。
    if event.floor_id is not None and not store.floor_in_scope(event.floor_id):
        raise api.SiteScopeDenied("floor 不在當前 site 情境")
    if event.zone_id is not None and not store.zone_in_scope(event.zone_id):
        raise api.SiteScopeDenied("zone 不在當前 site 情境")
    # application 邊界強制授權，避免其他內部 caller 繞過 HTTP route。
    # 回覆只說權限不足，不透露裝置、人裝 grant、角色或硬體能力究竟哪一項不存在。
    if not store.sos_trigger_authorized(principal_id, event.device_id, trigger_source):
        raise PermissionDenied("safety.sos.trigger_self")
    # evidence_summary 保存 simulated＋payload_hash＋server_receipt_id（0005 無專欄；供冪等比對與詳情可辨）。
    server_receipt_id = str(uuid.uuid4())
    esum = {"simulated": bool(simulated), "payload_hash": payload_hash, "server_receipt_id": server_receipt_id}
    # SAFE-SOS 冪等（blueprint/08 SAFE-SOS-001/002）：先查同 (sos, client_event_id) 未結事件。
    #   同 payload_hash→回原 receipt（冪等重放，非 409）；不同 payload_hash→409 SOS_IDEMPOTENCY_CONFLICT。
    existing = store.find_open_by_dedupe("sos", client_event_id)
    if existing is not None:
        return _replay_or_conflict(existing, payload_hash)
    try:
        persisted = store.insert_open_event(event, evidence_summary=esum)
    except api.DuplicateOpenEvent:
        # 競態：find 與 insert 之間有並發建立→以同交易內 savepoint 回滾後重查比對（冪等/衝突）。
        existing = store.find_open_by_dedupe("sos", client_event_id)
        if existing is None:
            raise
        return _replay_or_conflict(existing, payload_hash)
    return SosServerReceipt(
        sos_event_id=event.id, server_receipt_id=server_receipt_id,
        server_received_at=persisted.get("server_received_at") or datetime.now(timezone.utc).isoformat(),
        aggregate_version=int(persisted.get("aggregate_version", 1)),
    )


def _replay_or_conflict(existing: Dict[str, Any], payload_hash: str) -> SosServerReceipt:
    """SAFE-SOS-001：同 payload_hash→回原 server receipt（冪等重放）；SAFE-SOS-002：不同→409。"""
    es = existing.get("evidence_summary") or {}
    if es.get("payload_hash") == payload_hash:
        stored_receipt_id = es.get("server_receipt_id")
        # fail-closed（Codex R4 Minor#3）：缺存 server_receipt_id＝無法保證同一張 receipt，不得隨機生（否則每次重放回不同值）。
        # 現況本切片建立必寫 server_receipt_id；缺值＝legacy/異常資料→以衝突回報，不偽造冪等保證。
        if not is_uuid(stored_receipt_id):
            raise api.DuplicateOpenEvent(
                "既有未結事件缺 server_receipt_id、無法確保冪等重放一致（fail-closed）→ 視為衝突")
        return SosServerReceipt(
            sos_event_id=existing["id"],
            server_receipt_id=stored_receipt_id,
            server_received_at=existing["server_received_at"],
            aggregate_version=int(existing.get("aggregate_version", 1)),
        )
    raise api.DuplicateOpenEvent("同 client_event_id 不同 payload_hash（SAFE-SOS-002）→ 衝突")


def evaluate_asset_geofence(store: SafetyEventStore, *, asset_id: str, site_id: str, floor_id: str,
                            local_x: float, local_y: float, now: datetime) -> List[Dict[str, Any]]:
    """PLATFORM-GEOFENCE-DWELL-EVENTS 規則切片入口：由定位點命中 zone、推進圍籬狀態機、回事件決策。

    流程：store.zone_containing（PostGIS 命中、RLS＋site-scope）→ 載入/初始化狀態 → domain.evaluate_geofence（純判定）
    → 落庫新狀態。回事件決策清單（帶 subject_ref=asset_id＋zone_id＋occurred_at）。不直寫他表、不自動對外發送。
    live 接線（worker/endpoint）另開卡；本函式供整合測試與後續接線重用。去敏：事件不含原始座標、只有 zone_id＋時間。"""
    if not is_uuid(asset_id):
        raise ValidationError("asset_id 須為 UUID")
    if not is_uuid(site_id):
        raise ValidationError("site_id 須為 UUID")
    if not is_uuid(floor_id):
        raise ValidationError("floor_id 須為 UUID")
    # asset 須在當前 site 情境、且實際隸屬輸入 site（Codex Major：多站點不得把 A 站 asset 推進 B 站 zone）。
    asset_site = store.asset_site_id(asset_id)
    if asset_site is None:
        raise api.SiteScopeDenied("asset 不在當前 site 情境")
    if asset_site != site_id:
        raise api.SiteScopeDenied("asset 實際所屬 site 與輸入 site 不符")
    # 序列化並行評估（advisory lock＋FOR UPDATE）；dwell 一次性不受並行破壞。
    state = store.get_geofence_state_for_update(asset_id) or GeofenceState()
    observed_zone = store.zone_containing(site_id, floor_id, local_x, local_y)
    # D3 真接通：entry_dwell 取「欲進入之候選/命中 zone」、exit_dwell 取「欲離開之已確認 zone」門檻（zones 權威）；
    # stay_too_long 取 safety_rule_profiles 規則參數。查無門檻則回退預設（GeofenceParams 內建 5/10）。
    entry_dwell, exit_dwell = 5.0, 10.0
    if observed_zone is not None:
        dp = store.zone_dwell_params(observed_zone)
        if dp is not None:
            entry_dwell = dp[0]
    if state.confirmed_zone_id is not None:
        dp = store.zone_dwell_params(state.confirmed_zone_id)
        if dp is not None:
            exit_dwell = dp[1]
    stay_too_long = store.geofence_stay_too_long_sec(site_id)
    params = GeofenceParams(entry_dwell_sec=entry_dwell, exit_dwell_sec=exit_dwell,
                            stay_too_long_sec=stay_too_long)
    events, new_state = evaluate_geofence(state, observed_zone, now, params)
    store.save_geofence_state(asset_id, new_state)
    return [{"event_type": e["event_type"], "zone_id": e["zone_id"],
             "subject_ref": asset_id, "occurred_at": now.isoformat()} for e in events]


def evaluate_dispatch_transition(store: SafetyEventStore, *, asset_id: str, new_status: str,
                                 now: datetime, floor_id: Optional[str] = None,
                                 zone_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """PLATFORM-DISPATCH-EVENTS 入口：人員 asset 調度狀態轉移 → 事件決策（緊急調度、非監控）。

    流程（序列化並行）：驗 asset 為 person（否→SiteScopeDenied）→ FOR UPDATE 載入前狀態 → domain.evaluate_dispatch（純偵測轉移）
    → 落庫新狀態。回事件決策（帶 subject_ref=asset_id＋floor/zone＋occurred_at＋purpose=dispatch_safety）。
    不接 worker/endpoint（live 接線另卡）；對外輸出經 FHIR egress gateway 的 consent/去敏閘。去敏：不含原始座標/真名。"""
    if not is_uuid(asset_id):
        raise ValidationError("asset_id 須為 UUID")
    if floor_id is not None and not is_uuid(floor_id):
        raise ValidationError("floor_id 須為 UUID 或省略")
    if zone_id is not None and not is_uuid(zone_id):
        raise ValidationError("zone_id 須為 UUID 或省略")
    # 人員調度僅對 person asset（跨租戶/非 person→擋）。
    if not store.asset_is_person(asset_id):
        raise api.SiteScopeDenied("asset 非 person 型或不在當前 site 情境")
    # floor/zone 同受 site-scope（Codex Major：不得把任意外部 floor/zone 原樣帶入事件）。跨站/跨租戶→403。
    if floor_id is not None and not store.floor_in_scope(floor_id):
        raise api.SiteScopeDenied("floor 不在當前 site 情境")
    if zone_id is not None and not store.zone_in_scope(zone_id):
        raise api.SiteScopeDenied("zone 不在當前 site 情境")
    prev = store.get_dispatch_state_for_update(asset_id)
    prev_status = prev.dispatch_status if prev is not None else None
    events, new_state = evaluate_dispatch(prev_status, new_status, now)
    # 僅在實際轉移（或首見）時落庫；同狀態不重寫 since/不升版（避免常態輪詢痕跡，Codex Minor churn）。
    if events or prev is None:
        store.save_dispatch_state(asset_id, new_state, now)
    return [{"event_type": e["event_type"], "purpose": e["purpose"], "subject_ref": asset_id,
             "floor_id": floor_id, "zone_id": zone_id, "occurred_at": now.isoformat()} for e in events]


def list_safety_events(store: SafetyEventStore, *, site_id: Optional[str] = None,
                       event_type: Optional[str] = None, status: Optional[str] = None,
                       cursor: Optional[str] = None) -> Dict[str, Any]:
    """列出當前情境事件（RLS＋site-scope）。回 {items, next_cursor}。

    event_type/status 以契約列舉驗證（非法→400、不靜默回 200）；cursor keyset 分頁，每頁 api.PAGE_SIZE 筆；
    尚有下一頁時回 next_cursor（base64url 編 (server_received_at,id)），否則 None。
    """
    if site_id is not None and not is_uuid(site_id):
        raise ValidationError("site_id 須為 UUID")
    etype = api.validate_event_type(event_type)
    st = api.validate_status(status)
    cur = api.decode_cursor(cursor)
    page = api.PAGE_SIZE
    rows = store.list_events(site_id=site_id, event_type=etype, status=st, cursor=cur, page_size=page)
    next_cursor = None
    if len(rows) > page:
        rows = rows[:page]
        last = rows[-1]
        next_cursor = api.encode_cursor(last["server_received_at"], last["id"])
    return {"items": rows, "next_cursor": next_cursor}


def get_safety_event(store: SafetyEventStore, event_id: str) -> Optional[Dict[str, Any]]:
    """單一事件詳情（RLS）；不存在/不在情境→None（route 回 404）。"""
    if not is_uuid(event_id):
        raise ValidationError("eventId 須為 UUID")
    return store.get_event(event_id)


_ACTION_CAPABILITY = {
    "acknowledge": "safety.event.acknowledge",
    "start_response": "safety.event.start_response",
    "confirm": "safety.event.confirm",
    "resolve": "safety.event.resolve",
}


def apply_safety_event_action(store: SafetyEventStore, *, event_id: str, action: str,
                              body: Dict[str, Any], principal_id: str,
                              idempotency_key: str, expected_version: int) -> Dict[str, Any]:
    """安全事件人工處理入口：範圍→權限→輸入→原子狀態轉移／分類。"""
    if action not in _ACTION_CAPABILITY:
        raise ValidationError("不支援的安全事件動作")
    if not is_uuid(event_id):
        raise ValidationError("eventId 須為 UUID")
    if not isinstance(body, dict):
        raise ValidationError("request body 必須是物件")
    api.validate_idempotency_key(idempotency_key)
    site_id = store.event_site_id(event_id)
    if site_id is None:
        raise api.EventNotFound("事件不存在或不在當前情境")
    require_capability(store, principal_id=principal_id,
                       capability_code=_ACTION_CAPABILITY[action], site_id=site_id)

    if action in ("acknowledge", "start_response"):
        allowed = {"reason_code", "note"}
    elif action == "confirm":
        allowed = {"classification", "reason_code", "note"}
    else:
        allowed = {"resolution_code", "note"}
    extra = set(body) - allowed
    missing = allowed - set(body)
    if extra or missing:
        raise ValidationError("欄位不符：missing=%s extra=%s" % (sorted(missing), sorted(extra)))

    reason_code = body.get("resolution_code") if action == "resolve" else body.get("reason_code")
    note = body.get("note")
    if not isinstance(reason_code, str) or not (2 <= len(reason_code.strip()) <= 64):
        raise ValidationError("reason/resolution code 須為 2..64 字元")
    note_limit = 2000 if action == "resolve" else 1000
    if not isinstance(note, str) or not (2 <= len(note.strip()) <= note_limit):
        raise ValidationError("note 須為 2..%d 字元" % note_limit)
    classification = body.get("classification") if action == "confirm" else None
    if action == "confirm" and classification not in CONFIRM_CLASSIFICATIONS:
        raise ValidationError("classification 不在允許列舉")

    canonical = json.dumps({"event_id": event_id, "action": action, "body": body,
                            "expected_version": expected_version},
                           sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    request_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return store.apply_event_action(
        event_id=event_id, action=action, expected_version=expected_version,
        actor_id=principal_id, reason_code=reason_code.strip(), note=note,
        classification=classification, idempotency_key=idempotency_key,
        request_hash=request_hash,
    )
