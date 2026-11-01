"""handover 應用層入口。

只編排 domain 的建立、提交、接受、拒絕與取消；不把接收者確認或差異說明省略掉。
"""
from .domain import (
    ActorContext, Handover, HandoverItem, PositionSnapshot, accept_handover, build_handover,
    cancel_handover, reject_handover, submit_handover,
)


def create_shift_handover(*args, **kwargs) -> Handover:
    return build_handover(*args, **kwargs)


def submit_shift_handover(handover: Handover, items, submitted_at: str, expected_version: int) -> Handover:
    return submit_handover(handover, items, submitted_at, expected_version)


def accept_shift_handover(handover: Handover, actor: ActorContext | None, receipts,
                          recompute_inputs, accepted_at: str, expected_version: int) -> Handover:
    return accept_handover(handover, actor, receipts, recompute_inputs, accepted_at, expected_version)


def handover_contract(handover: Handover) -> dict:
    """轉成 API 可用的純資料，保留版本與差異說明欄位。"""
    return {
        "id": handover.id, "code": handover.code, "from_user_id": handover.from_user_id,
        "to_user_id": handover.to_user_id, "shift_label": handover.shift_label,
        "status": handover.status, "inventory_session_id": handover.inventory_session_id,
        "row_version": handover.row_version,
        "items": [{"asset_id": item.asset_id, "condition_from": item.condition_from,
                   "return_state_snapshot": item.return_state_snapshot,
                   "condition_to": item.condition_to, "position_id": item.position_id,
                   "discrepancy_note": item.discrepancy_note,
                   "recomputed_return_state": item.recomputed_return_state}
                  for item in handover.items],
    }


def parse_handover_request(body: object) -> dict:
    if not isinstance(body, dict):
        raise ValueError("交接請求必須是 JSON object")
    required = ("handover_id", "code", "from_user_id", "to_user_id", "shift_label", "created_at")
    missing = [key for key in required if key not in body]
    if missing:
        raise ValueError("缺少欄位：" + ",".join(missing))
    return {key: body[key] for key in required} | {"inventory_session_id": body.get("inventory_session_id")}


def parse_submit_request(body: object) -> dict:
    if not isinstance(body, dict) or not isinstance(body.get("items"), list):
        raise ValueError("提交交接必須提供 items 陣列")
    items = []
    for raw in body["items"]:
        if not isinstance(raw, dict):
            raise ValueError("交接項目必須是 object")
        items.append(HandoverItem(
            asset_id=raw.get("asset_id"), condition_from=raw.get("condition_from"),
            return_state_snapshot=raw.get("return_state_snapshot"), position_id=raw.get("position_id"),
        ))
    if not isinstance(body.get("submitted_at"), str) or not isinstance(body.get("expected_version"), int):
        raise ValueError("submitted_at 與 expected_version 必填")
    return {"items": items, "submitted_at": body["submitted_at"], "expected_version": body["expected_version"]}


def parse_accept_request(body: object) -> dict:
    if not isinstance(body, dict) or not isinstance(body.get("receipts"), dict) or not isinstance(body.get("recompute_inputs"), dict):
        raise ValueError("接受交接必須提供 receipts 與 recompute_inputs")
    recompute = {}
    for asset_id, raw in body["recompute_inputs"].items():
        if not isinstance(raw, dict):
            raise ValueError("recompute_inputs 項目必須是 object")
        position_raw = raw.get("position")
        position = None if position_raw is None else PositionSnapshot(
            zone_id=position_raw.get("zone_id"), quality_score=position_raw.get("quality_score"),
            age_sec=position_raw.get("age_sec"), position_id=position_raw.get("position_id"),
        )
        recompute[asset_id] = {**raw, "position": position}
        recompute[asset_id].pop("evaluated_at", None)
    if not isinstance(body.get("accepted_at"), str) or not isinstance(body.get("expected_version"), int):
        raise ValueError("accepted_at 與 expected_version 必填")
    return {"receipts": body["receipts"], "recompute_inputs": recompute,
            "accepted_at": body["accepted_at"], "expected_version": body["expected_version"]}


def parse_reject_request(body: object) -> dict:
    if not isinstance(body, dict) or not isinstance(body.get("reason"), str) or not body["reason"].strip():
        raise ValueError("拒絕交接必須提供 reason")
    if not isinstance(body.get("rejected_at"), str) or not isinstance(body.get("expected_version"), int):
        raise ValueError("rejected_at 與 expected_version 必填")
    return {"reason": body["reason"].strip(), "rejected_at": body["rejected_at"],
            "expected_version": body["expected_version"]}


__all__ = ["create_shift_handover", "submit_shift_handover", "accept_shift_handover", "handover_contract", "parse_handover_request", "parse_submit_request", "parse_accept_request", "parse_reject_request",
           "reject_handover", "cancel_handover", "PositionSnapshot"]
