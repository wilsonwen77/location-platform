"""把已驗證的 principal 轉成 transaction-local 情境注入語句（SET LOCAL app.*）。

承接 T03 契約：RLS 只信 app.installation_id / app.tenant_id / app.user_id / app.site_ids
（infra/migrations/0001_extensions_roles.sql:29-47），缺值→NULL→比對不中→fail closed。
本檔只產生語句字串；實際在交易內執行、以及連線歸還前清場（RESET/DISCARD）由 apps/api-host/db.py 負責。

純標準庫（uuid/typing），可被 docker 驗收 harness 直接 import，不需 fastapi/sqlalchemy。
所有值先以 uuid.UUID() 驗證格式（fail-closed、防注入），非法即拋 ValueError。
"""
from __future__ import annotations

import uuid

from .application import VerifiedPrincipal


def _uuid(value: str, field: str) -> str:
    try:
        return str(uuid.UUID(value))
    except Exception as exc:  # noqa: BLE001
        raise ValueError("情境欄位 %s 不是合法 UUID: %r" % (field, value)) from exc


def build_context_statements(principal: VerifiedPrincipal) -> list[str]:
    """回傳一串 `SET LOCAL app.*` 語句（需在同一交易內、COMMIT 前執行）。

    F5 修補：移除公開 site_ids 參數——站點 scope 絕不採信呼叫端（request body）傳入值，
    只能由已驗證 ActiveContext 的 DB 查詢結果衍生（見 apps/api-host/db.py:load_current_user）。
    tenant 隔離只靠 token 內單一 ActiveContext 投影的 installation_id + tenant_id（對應 0002 的 RLS policy）；
    缺值→NULL→比對不中→fail closed。
    """
    inst = _uuid(principal.installation_id, "installation_id")
    tenant = _uuid(principal.tenant_id, "tenant_id")
    user = _uuid(principal.user_id, "user_id")
    return [
        "SET LOCAL app.installation_id = '%s'" % inst,
        "SET LOCAL app.tenant_id = '%s'" % tenant,
        "SET LOCAL app.user_id = '%s'" % user,
    ]
