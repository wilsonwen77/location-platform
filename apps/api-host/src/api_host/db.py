"""api-host 資料庫接取：engine 與 per-request transaction-local 情境。

承接 T03：每請求在交易內以 `SET LOCAL ROLE app_api` + `SET LOCAL app.*`（由 identity.context 產生）
注入情境，COMMIT 後自動清除；連線歸還連線池前再 `DISCARD ALL`（雙保險，意圖:28）。
RLS 只信這些 transaction-local 值，缺值→fail closed。
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator, Optional

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Connection, Engine

from modules.identity.application import VerifiedPrincipal
from modules.identity.context import build_context_statements
from modules.identity.domain import AUTH_TOKEN_INVALID, AuthError, DenyReason
from modules.authorization.adapters.role_sql import SqlRoleRepository


def make_engine(dsn: str) -> Engine:
    engine = create_engine(dsn, future=True, pool_pre_ping=True)

    @event.listens_for(engine, "reset")
    def _discard_all(dbapi_conn, connection_record, reset_state):  # noqa: ANN001
        # 連線歸還前清場：確保不殘留 ROLE/SET/情境給下一請求（意圖:28 的加固）。
        # psycopg2 非 autocommit 下每個 execute 都在交易內，而 DISCARD ALL 不得在交易塊內跑；
        # 故先 rollback 清掉未結交易，切 autocommit 執行 DISCARD ALL，再切回。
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
def request_context(engine: Engine, principal: VerifiedPrincipal) -> Iterator[Connection]:
    # F5：不接受呼叫端傳入 site_ids。流程：設 base 情境（installation/tenant/user）→ 在 RLS 下
    # 驗證 ActiveContext 歸屬此 principal（F3）→ 由 DB 權威 site_id 設 `SET LOCAL app.site_ids`
    # （滿足 intent:28 的每請求 site_ids 情境；來源是 DB 非 body）→ 才把連線交給路由。
    conn = engine.connect()
    try:
        trans = conn.begin()
        try:
            conn.execute(text("SET LOCAL ROLE app_api"))
            for stmt in build_context_statements(principal):
                conn.execute(text(stmt))
            # F3+F5：ActiveContext 必須 id 且 principal_id 同時相符；不符＝無效 token（fail-closed）。
            ctx = conn.execute(
                text("SELECT site_id FROM active_contexts WHERE id = :cid AND principal_id = :pid"),
                {"cid": principal.active_context_id, "pid": principal.user_id},
            ).first()
            if ctx is None:
                raise AuthError(AUTH_TOKEN_INVALID, DenyReason.MALFORMED,
                                "ActiveContext 不屬此 principal")
            if ctx[0] is not None:
                # ctx[0] 為 DB 權威 UUID（非 body），直接以字面值設 app.site_ids。
                conn.execute(text("SET LOCAL app.site_ids = '%s'" % str(ctx[0])))
            yield conn
            trans.commit()
        except Exception:
            trans.rollback()
            raise
    finally:
        conn.close()


def load_current_user(conn: Connection, principal: VerifiedPrincipal) -> Optional[dict]:
    """在 RLS 情境下讀 principal，投影成 T02 CurrentUser 結構。

    site_ids 來源＝交易內已設的 `app.site_ids`（由 request_context 從已驗證 ActiveContext 的
    DB 權威值設定），而非 request body——與 SET LOCAL 單一真相一致。principal 在 RLS 下查不到
    （不屬當前租戶情境）→ 回 None，呼叫端視為無效（不洩漏存在與否）。ActiveContext 歸屬已在
    request_context 驗證並以 401 擋下。
    """
    row = conn.execute(
        text("SELECT id, tenant_id, display_name FROM principals WHERE id = :pid"),
        {"pid": principal.user_id},
    ).first()
    if row is None:
        return None
    sid_setting = conn.execute(text("SELECT current_setting('app.site_ids', true)")).scalar()
    site_ids = [s for s in (sid_setting or "").split(",") if s]
    # PLATFORM-RBAC-ME-ROLES：依 DB 實際有效角色指派計算（過期/撤銷/停用不計；RLS 隔離 tenant、
    # site-scoped 指派僅當其 site 在當前情境 site_ids 內）。取代原寫死 roles:[]。後端為最終權限判斷。
    roles = SqlRoleRepository(conn).roles_for_principal(principal.user_id, site_ids)
    return {
        "id": str(row[0]),
        "tenant_id": str(row[1]),
        "display_name": row[2] or "",
        "roles": roles,
        "site_ids": site_ids,
    }
