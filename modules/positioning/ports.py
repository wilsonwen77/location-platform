"""positioning 對外 port 介面。

跨模組一律經此 port；不直接讀別模組的表。tenant/site 由情境＋RLS 決定（真機於 T08C adapter）。
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Protocol


class ProfileProvider(Protocol):
    def active_profile(self, site_id: str) -> Optional[Dict[str, Any]]:
        """回該 site 目前 active 的 position_profile（含 parameters）；無→None。
        真機為 `SELECT ... FROM position_profiles WHERE site_id=? AND status='active'`（RLS 內）。
        application 據此取門檻/權重；None→NoActiveProfile。"""
        ...
