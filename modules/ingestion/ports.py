"""ingestion 對外 port 介面。

跨模組一律經此 port；不直接改別模組的表。tenant/installation 由 adapter 以 DB 情境函式寫入，
不經任何方法參數傳入（承接 T04：不採信 request body 的租戶/站點）。真機 adapter 於 T07C 實作。
"""
from __future__ import annotations

from typing import Optional, Protocol


class BatchIdempotencyStore(Protocol):
    def get_existing_payload_sha(self, device_id: str, batch_id: str) -> Optional[str]:
        """在目前情境（RLS）內查同 (device_id, batch_id) 既存批次的 payload_sha256；無→None。
        真機為 `SELECT payload_sha256 FROM observation_batches WHERE device_id=? AND id=?`
        （unique(device_id,id)，RLS 僅見同租戶）。application 據此判冪等重放／INGEST_IDEMPOTENCY_CONFLICT。"""
        ...


class BindingResolver(Protocol):
    def resolve_asset_id(self, device_id: str, observed_at: str) -> Optional[str]:
        """以 observed_at 查該 device 當時有效綁定對應的 asset_id；無綁定→None（asset_id 留空、不拒批）。
        真機委派 bindings 模組（T06）在 RLS 內解析：valid_from<=observed_at<coalesce(valid_until,∞)。"""
        ...
