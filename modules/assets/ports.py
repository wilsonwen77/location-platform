"""assets 對外 port 介面。

跨模組一律經此 port；不直接改別模組的表。tenant/installation 由 adapter 以 DB 情境函式寫入，
不經由任何方法參數傳入（承接 T04：不採信 request body 的租戶/站點）。
"""
from __future__ import annotations

from typing import List, Optional, Protocol, Tuple

from .domain import Asset, CreateAssetData


class AssetRepository(Protocol):
    def site_in_scope(self, site_id: str) -> bool:
        """目標 site 是否落在目前情境允許範圍（app.current_site_ids() 為 NULL＝租戶內全站）。"""
        ...

    def list_assets(self, *, site_id: str, status: Optional[str],
                    asset_type: Optional[str], after_id: Optional[str], limit: int) -> List[Asset]:
        ...

    def create_asset(self, data: CreateAssetData) -> Asset:
        """以 DB 情境的 tenant/installation 寫入；跨租戶 site→23503、重複 code→23505 轉領域例外。"""
        ...

    def get_asset(self, asset_id: str) -> Optional[Asset]:
        ...

    def update_asset(self, asset_id: str, expected_row_version: int,
                     changes: dict) -> Tuple[str, Optional[Asset]]:
        """回 (outcome, asset)：outcome ∈ {'updated','version_conflict','not_found'}。"""
        ...
