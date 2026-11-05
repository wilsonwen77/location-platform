"""outbox 應用層用例（PLATFORM-T13 publisher wiring）。

Use-cases：
- `enqueue_event(repo, **envelope_kwargs)`：對齊 domain.build_envelope 建合法 envelope → repo.append。
- `publish_pending(repo, dispatcher, *, installation_id, tenant_id, now_rfc3339)`：
  取出未發 → 紅線語意閘（拒 safety.sos.* 外送） → dispatcher.dispatch → repo.mark_published。
  失敗（Exception）envelope 保留未發；紅線拒絕計入 refused、整段遞送中止。

紅線：event_type 以 `safety.sos` 開頭即為「可能致使真人安全決策外部化」之事件；此類事件絕不能由
publisher 直接經任意 dispatcher 外送。必擲 ForbiddenExternalDispatch；若要外送必經 Wilson 紅線審批
（另卡，非本層）。
"""
from __future__ import annotations

from typing import Mapping, Optional

from ..audit.domain import build_envelope
from .ports import ExternalDispatcher, OutboxRepository


class ForbiddenExternalDispatch(Exception):
    """publisher 紅線：拒絕對 SOS 類 envelope 執行外部遞送。"""

    def __init__(self, event_id: str, event_type: str) -> None:
        super().__init__(f"ForbiddenExternalDispatch: event_id={event_id!r} event_type={event_type!r}")
        self.event_id = event_id
        self.event_type = event_type


class MalformedEnvelope(Exception):
    """publisher fail-closed：envelope 缺 event_type 或型別不正時立即中止，envelope 保留未發。

    紅線守門（_is_sos_event）依賴 event_type；若 Repository 回傳無法識別的 Mapping，
    守門會失效（fail-open）。此例改為 fail-closed：中止 publish_pending、不遞送任何筆。
    """

    def __init__(self, event_id: object, reason: str) -> None:
        super().__init__(f"MalformedEnvelope: event_id={event_id!r} reason={reason}")
        self.event_id = event_id
        self.reason = reason


_SOS_PREFIX = "safety.sos"


def _canonical_event_type(envelope: Mapping) -> str:
    """從 envelope 取 event_type 並正規化：
    - 先查 'event_type'；缺則掃全 key 做大小寫不敏感尋找（擋 'EVENT_TYPE' 類 fail-open）。
    - 必為「正宗 str」（經 `str()` 轉型；擋 str 子類 __eq__ 覆寫）；否則擲 MalformedEnvelope。
    - 回傳 .lower() 之真 str，供 startswith / 等值比對。
    """
    et = envelope.get("event_type")
    if et is None:
        for k, v in envelope.items():
            if isinstance(k, str) and k.lower() == "event_type":
                et = v
                break
    if not isinstance(et, str):
        raise MalformedEnvelope(envelope.get("event_id"), f"event_type must be str, got {type(et).__name__}")
    # 正規化為正宗 str lower-case（str() 把 str 子類轉純 str；再 .lower() 走原生比較）
    return str(et).lower()


def _is_sos_event_canonical(canonical_event_type: str) -> bool:
    """對已正規化（真 str + lowercase）之 event_type 做 SOS prefix 比對。"""
    return canonical_event_type == _SOS_PREFIX or canonical_event_type.startswith(_SOS_PREFIX + ".")


def enqueue_event(repo: OutboxRepository, *, event_id: str, event_type: str,
                  installation_id: str, tenant_id: str,
                  aggregate_type: str, aggregate_id: str, aggregate_version: int,
                  occurred_at: str, trace_id: str, schema_version: int = 1,
                  site_id: Optional[str] = None,
                  payload: Optional[Mapping] = None) -> Mapping:
    """建 envelope（經 domain.build_envelope 驗證） → repo.append → 回傳 envelope（供上層審計 / 回傳）。"""
    envelope = build_envelope(
        event_id=event_id,
        event_type=event_type,
        schema_version=schema_version,
        installation_id=installation_id,
        tenant_id=tenant_id,
        site_id=site_id,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        aggregate_version=aggregate_version,
        occurred_at=occurred_at,
        trace_id=trace_id,
        payload=payload,
    )
    repo.append(envelope)
    return envelope


def publish_pending(repo: OutboxRepository, dispatcher: ExternalDispatcher, *,
                    installation_id: str, tenant_id: str, now_rfc3339: str) -> dict:
    """批次遞送未發 envelope。fail-closed 順序：

    對每一筆：
      1. 合約檢：取正規化 event_type（真 str + lowercase；case-insensitive key）；
         失敗 → 擲 MalformedEnvelope（整段中止、envelope 保留未發）。
      2. 紅線語意閘：canonical event_type 以 `safety.sos` 開頭或等於 `safety.sos`
         → 擲 ForbiddenExternalDispatch（整段中止、envelope 保留未發）。
      3. dispatcher.dispatch(envelope)；擲 Exception → 保留未發、計入 failed、繼續下一筆。
      4. 成功則 repo.mark_published(event_id, tenant_id, now_rfc3339)；回傳 False（已發）則計入 duplicate。
    回傳統計：{ published: int, failed: int, refused: int }（refused 僅在紅線拒絕時為 1，因紅線即刻中止）。
    """
    pending = tuple(repo.iter_unpublished(installation_id=installation_id, tenant_id=tenant_id))
    published = 0
    failed = 0
    refused = 0
    for envelope in pending:
        # 1. 合約檢（fail-closed）：event_type 必為可識別 str；否則立即中止，envelope 保留未發。
        canonical_et = _canonical_event_type(envelope)
        # 2. 紅線語意閘
        if _is_sos_event_canonical(canonical_et):
            refused += 1
            raise ForbiddenExternalDispatch(
                event_id=str(envelope.get("event_id")),
                event_type=canonical_et,
            )
        # 3. 外部遞送
        try:
            dispatcher.dispatch(envelope)
        except Exception:
            failed += 1
            continue
        # 4. 標記 published_at
        changed = repo.mark_published(
            event_id=envelope["event_id"], tenant_id=tenant_id, published_at=now_rfc3339,
        )
        if changed:
            published += 1
    return {"published": published, "failed": failed, "refused": refused}


__all__ = [
    "ForbiddenExternalDispatch",
    "MalformedEnvelope",
    "enqueue_event",
    "publish_pending",
]
