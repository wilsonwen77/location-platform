"""facilities（sites）領域模型：Site 實體與契約投影。

純標準庫（dataclasses），不依賴 fastapi/sqlalchemy，供 application/adapter 共用與單元測試。
對外結構對齊 T02 已凍結契約 Base_Site（id, code, name, site_type, timezone, status）。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict


@dataclass(frozen=True)
class Site:
    id: str
    code: str
    name: str
    site_type: str
    timezone: str
    status: str

    def to_contract(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "code": self.code,
            "name": self.name,
            "site_type": self.site_type,
            "timezone": self.timezone,
            "status": self.status,
        }
