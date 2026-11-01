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


__all__ = ["start_count", "classify_asset", "review_asset", "finish_count",
           "evaluate_return_state", "start_inventory_session", "to_review"]
