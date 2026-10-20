"""facilities 對外 port 介面。

/v1/sites 契約僅有 list（T02 generated 無 CreateSiteRequest），故本 port 只提供唯讀查詢；
sites 的寫入（provisioning）屬後續任務且契約未定義，本輪不開。
跨模組一律經此 port，不直接改別模組的表。
"""
from __future__ import annotations

from typing import List, Optional, Protocol

from .domain import Site


class SiteRepository(Protocol):
    def context_site_ids(self) -> Optional[List[str]]:
        """目前情境允許的 site 範圍；None＝租戶內全站（未釘選單一 site）。"""
        ...

    def list_sites(self) -> List[Site]:
        """RLS（租戶）＋情境 site scope 下可見的 sites。"""
        ...
