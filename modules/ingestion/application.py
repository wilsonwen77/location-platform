"""ingestion 應用層用例（內部；不對外開 HTTP，端點於 T07C）。

匯入批次流程：
1. 封套驗證（validate_batch_envelope）——硬失敗→ValidationError/BatchTooLarge（整批不進）。
2. payload_sha256 規範化雜湊。
3. 冪等判定（字典 §5.1，id＝冪等鍵）：既存同 hash→冪等重放（idempotent_replay=True，決定論重算、無副作用）；
   既存異 hash→IdempotencyConflict（INGEST_IDEMPOTENCY_CONFLICT）；無既存→新建。
4. 逐筆驗證收集 item_errors（部分接受）：有效筆以 observed_at 經 BindingResolver 回填 asset_id（無綁定→None、不拒批）。
5. 聚合 status：全有效=accepted、部分=partial、全無效=rejected（字典 §5.1 ingest_status）。

授權與承重：tenant 隔離＝T03 FORCE RLS（adapter 在已注入情境連線執行，T07C）；本層不接受、不讀取任何租戶識別。
本層無儲存副作用（純判定＋解析）；真正寫入 observation_batches/observations 於 T07C adapter。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

from .domain import (
    BatchEnvelope,
    IdempotencyConflict,
    ValidationError,
    compute_payload_sha256,
    validate_batch_envelope,
    validate_observation_item,
)
from .ports import BatchIdempotencyStore, BindingResolver


@dataclass(frozen=True)
class IngestResult:
    batch_id: str
    status: str                 # accepted / partial / rejected
    accepted_count: int
    rejected_count: int
    payload_sha256: str
    idempotent_replay: bool
    item_errors: List[Dict[str, Any]] = field(default_factory=list)
    items: List[Dict[str, Any]] = field(default_factory=list)  # 已接受且回填 asset_id 的觀測


def ingest_batch(store: BatchIdempotencyStore, resolver: BindingResolver, body: Any) -> IngestResult:
    """匯入一批觀測：封套驗證→payload_sha256→冪等判定→逐筆驗證＋綁定解析→聚合。

    封套硬失敗拋 ValidationError/BatchTooLarge；冪等衝突拋 IdempotencyConflict。
    逐筆軟失敗不拋，收集成 item_errors 並以 status 反映（accepted/partial/rejected）。
    """
    envelope: BatchEnvelope
    observations: List[Any]
    envelope, observations = validate_batch_envelope(body)

    payload_sha256 = compute_payload_sha256(body)

    idempotent_replay = False
    existing = store.get_existing_payload_sha(envelope.device_id, envelope.batch_id)
    if existing is not None:
        if existing != payload_sha256:
            raise IdempotencyConflict(
                "batch %s 既存 payload_sha256 不同（INGEST_IDEMPOTENCY_CONFLICT）" % envelope.batch_id
            )
        idempotent_replay = True  # 既存同 hash＝冪等重放；以下仍決定論重算（無副作用）。

    accepted_items: List[Dict[str, Any]] = []
    item_errors: List[Dict[str, Any]] = []
    for idx, raw in enumerate(observations):
        try:
            obs = validate_observation_item(raw, envelope.sequence_start, envelope.sequence_end)
        except ValidationError as exc:
            # 內部逐筆錯誤形狀（index＋穩定 code＋detail）。對外契約 Problem
            # （type/title/status/code/trace_id、additionalProperties=false）之 wire 映射屬 T07C（HTTP 層，
            # trace_id/status 為請求範疇）；本層不冒充 Problem，只提供穩定 code 供 T07C mapper 使用。
            item_errors.append({"index": idx, "code": "OBSERVATION_INVALID", "detail": str(exc)})
            continue
        asset_id = resolver.resolve_asset_id(envelope.device_id, obs.observed_at)
        record = obs.to_dict()
        record["asset_id"] = asset_id  # 無綁定→None（schema 允許空），不拒批
        accepted_items.append(record)

    accepted_count = len(accepted_items)
    rejected_count = len(item_errors)
    if accepted_count == 0:
        status = "rejected"
    elif rejected_count == 0:
        status = "accepted"
    else:
        status = "partial"

    return IngestResult(
        batch_id=envelope.batch_id,
        status=status,
        accepted_count=accepted_count,
        rejected_count=rejected_count,
        payload_sha256=payload_sha256,
        idempotent_replay=idempotent_replay,
        item_errors=item_errors,
        items=accepted_items,
    )
