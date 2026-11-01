"""handover 應用層入口。

只編排 domain 的建立、提交、接受、拒絕與取消；不把接收者確認或差異說明省略掉。
"""
from .domain import (
    ActorContext, Handover, PositionSnapshot, accept_handover, build_handover,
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


__all__ = ["create_shift_handover", "submit_shift_handover", "accept_shift_handover", "handover_contract", "parse_handover_request",
           "reject_handover", "cancel_handover", "PositionSnapshot"]
