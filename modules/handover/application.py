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


__all__ = ["create_shift_handover", "submit_shift_handover", "accept_shift_handover",
           "reject_handover", "cancel_handover", "PositionSnapshot"]
