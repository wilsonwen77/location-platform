"""worker 的資料庫接取：engine 與 transaction-local 系統情境（無 JWT principal）。

背景 worker 非 HTTP 請求、無登入身分，故不走 apps/api-host/db.request_context（它要 VerifiedPrincipal
＋驗 ActiveContext）。改以「系統情境」：在交易內 `SET LOCAL ROLE app_worker` ＋ `SET LOCAL app.installation_id/
tenant_id`（由控制端以明確 UUID 傳入、先驗格式），讓既有 FORCE RLS 以同一組 app.* 判定租戶隔離——不繞過 RLS，
只是情境來源換成「受信任的排程端逐租戶指定」而非 token。site_ids 不設＝全租戶站點（worker 跨站處理）。

鐵則：RLS 只信 app.installation_id/app.tenant_id（0010/0011 policy）；缺值→NULL→fail closed。
連線歸還前 DISCARD ALL 清場（與 api-host 一致）。app_worker 角色之授權見 migration 0002-0013 GRANT。
"""
from __future__ import annotations

import uuid
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Connection, Engine


def _uuid(value: str, field: str) -> str:
    try:
        return str(uuid.UUID(value))
    except Exception as exc:  # noqa: BLE001
        raise ValueError("worker 情境欄位 %s 不是合法 UUID: %r" % (field, value)) from exc


def make_worker_engine(dsn: str) -> Engine:
    engine = create_engine(dsn, future=True, pool_pre_ping=True)

    @event.listens_for(engine, "reset")
    def _discard_all(dbapi_conn, connection_record, reset_state):  # noqa: ANN001
        dbapi_conn.rollback()
        dbapi_conn.autocommit = True
        try:
            cur = dbapi_conn.cursor()
            try:
                cur.execute("DISCARD ALL")
            finally:
                cur.close()
        finally:
            dbapi_conn.autocommit = False

    return engine


@contextmanager
def worker_context(engine: Engine, installation_id: str, tenant_id: str) -> Iterator[Connection]:
    """交易內注入 worker 系統情境（app_worker 角色＋app.installation_id/tenant_id）。COMMIT 後自動清除。

    installation_id/tenant_id 先以 uuid 驗格式（fail-closed、防注入）；非法即 ValueError、不開交易。
    """
    inst = _uuid(installation_id, "installation_id")
    ten = _uuid(tenant_id, "tenant_id")
    conn = engine.connect()
    try:
        trans = conn.begin()
        try:
            conn.execute(text("SET LOCAL ROLE app_worker"))
            conn.execute(text("SET LOCAL app.installation_id = '%s'" % inst))
            conn.execute(text("SET LOCAL app.tenant_id = '%s'" % ten))
            yield conn
            trans.commit()
        except Exception:
            trans.rollback()
            raise
    finally:
        conn.close()
