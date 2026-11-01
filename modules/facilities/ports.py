"""facilities 對外 port 介面。

/v1/sites 契約僅有 list（T02 generated 無 CreateSiteRequest），故本 port 只提供唯讀查詢；
sites 的寫入（provisioning）屬後續任務且契約未定義，本輪不開。
跨模組一律經此 port，不直接改別模組的表。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Protocol, Tuple

from .domain import Building, FloorGeometry, Site


class SiteRepository(Protocol):
    def context_site_ids(self) -> Optional[List[str]]:
        """目前情境允許的 site 範圍；None＝租戶內全站（未釘選單一 site）。"""
        ...

    def list_sites(self) -> List[Site]:
        """RLS（租戶）＋情境 site scope 下可見的 sites。"""
        ...


class BuildingRepository(Protocol):
    def site_in_scope(self, site_id: str) -> bool:
        """site 是否在已驗證 ActiveContext 允許範圍。"""
        ...

    def list_buildings(self, site_id: str, status: Optional[str]) -> List[Building]:
        """回傳指定站點內、RLS 可見的大樓。"""
        ...

    def create_building(self, values: Dict[str, Any]) -> Building:
        """在目前租戶與指定站點建立大樓。"""
        ...

    def update_building(self, building_id: str, site_id: str, expected_version: int,
                        changes: Dict[str, Any]) -> Tuple[str, Optional[Building]]:
        """更新同站點的大樓；回傳 updated/not_found/version_conflict。"""
        ...


class FloorGeometryRepository(Protocol):
    def site_in_scope(self, site_id: str) -> bool:
        ...

    def list_floor_geometry(self, site_id: str, floor_id: Optional[str] = None) -> List[FloorGeometry]:
        """回傳目前租戶與 site scope 內的樓層幾何；只讀，不接受呼叫端範圍繞過。"""
        ...
