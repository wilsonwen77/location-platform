"""facilities 應用層用例：列出目前情境可見的 sites。

tenant 隔離由 T03 FORCE RLS（app.current_tenant()）保證；site scope 由已驗證 ActiveContext
衍生的 app.site_ids 決定（adapter 內以 app.current_site_ids() 過濾）。本層只負責投影成契約結構，
不接受呼叫端指定租戶/站點（承接 T04：情境由 token 決定、不採信 request body）。
"""
from __future__ import annotations

from typing import Any, Dict, List

from .ports import SiteRepository


def list_sites(repo: SiteRepository) -> List[Dict[str, Any]]:
    return [s.to_contract() for s in repo.list_sites()]
