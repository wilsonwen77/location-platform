"""inventory 應用層入口。

這一層只負責把外部用例導向既有純函式 domain；不在這裡偷偷做 DB 寫入或改變清點規則。
"""
from .domain import (
    InventorySession, PositionSnapshot, ActorContext,
    classify_session_item, complete_inventory_session, create_inventory_session,
    evaluate_return_state, review_session_item, start_inventory_session,
    to_review,
)


def start_count(*args, **kwargs) -> InventorySession:
    """建立清點 session；操作者授權與持久化由 API/adapter 層負責。"""
    return create_inventory_session(*args, **kwargs)


def classify_asset(session: InventorySession, asset_id: str, position: PositionSnapshot | None, **kwargs) -> InventorySession:
    return classify_session_item(session, asset_id, position, **kwargs)


def review_asset(session: InventorySession, asset_id: str, new_result: str,
                 reviewer: ActorContext | None, note: str, reviewed_at: str) -> InventorySession:
    return review_session_item(session, asset_id, new_result, reviewer, note, reviewed_at)


def finish_count(session: InventorySession, actor: ActorContext | None,
                 completed_at: str) -> InventorySession:
    return complete_inventory_session(session, actor, completed_at)


def session_contract(session: InventorySession) -> dict:
    """轉成 API 可用的純資料；不把 domain 物件直接暴露給 HTTP 層。"""
    return {
        "id": session.id, "code": session.code, "scope_zone_ids": list(session.scope_zone_ids),
        "cutoff_at": session.cutoff_at, "status": session.status,
        "row_version": session.row_version,
        "items": [{"asset_id": item.asset_id, "expected_zone_id": item.expected_zone_id,
                   "result": item.result, "observed_zone_id": item.observed_zone_id,
                   "evidence_position_id": item.evidence_position_id,
                   "reviewed_by": item.reviewed_by, "reviewed_at": item.reviewed_at,
                   "note": item.note} for item in session.items],
    }


def parse_count_request(body: object) -> dict:
    """檢查 HTTP 請求外形；不在這裡替使用者補造資產或位置。"""
    if not isinstance(body, dict):
        raise ValueError("清點請求必須是 JSON object")
    required = ("session_id", "code", "scope_zone_ids", "cutoff_at", "created_at")
    missing = [key for key in required if key not in body]
    if missing:
        raise ValueError("缺少欄位：" + ",".join(missing))
    if not isinstance(body["scope_zone_ids"], list):
        raise ValueError("scope_zone_ids 必須是陣列")
    return {key: body[key] for key in required} | {"active_assets": body.get("active_assets", [])}


__all__ = ["start_count", "classify_asset", "review_asset", "finish_count", "session_contract",
           "evaluate_return_state", "start_inventory_session", "to_review"]
