"""API host 進入點：FastAPI app、health、GET /v1/me、認證例外處理。

PLATFORM-T01 時只是可匯入空殼；本輪（T04）補上 app 物件、/health/live、/health/ready、
以及受 bearer JWT 保護的 /v1/me（滿足 T02 已凍結的 CurrentUser 契約）。
模組路由與其餘業務端點仍由後續任務掛載。
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse

from api_host import db, routes_auth_dev, routes_bindings, routes_civildefense, routes_handover, routes_inventory, routes_navigation, routes_observations, routes_positions, routes_resources, routes_safety, security
from modules.identity.application import VerifiedPrincipal
from modules.identity.domain import AUTH_TOKEN_INVALID, AuthError, DenyReason


def app_name() -> str:
    return "location-api-host"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_app(
    *, dsn: str | None = None, auth: security.AuthConfig | None = None,
    clock=None, secrets=None, revocation=None, authz=None,
    bindings_hmac_key: bytes | None = None,
) -> FastAPI:
    app = FastAPI(title="location-api-host")
    app.state.auth = auth
    # PLATFORM-T06C：識別碼查找雜湊的 HMAC 金鑰（注入、不內嵌）；缺則 /v1/bindings fail-closed 503。
    app.state.bindings_hmac_key = bindings_hmac_key
    app.state.clock = clock or security.SystemClock()
    app.state.secrets = secrets
    # F2 修補：撤銷檢查不得 fail-open。不再預設 NoRevocation()——未注入 revocation adapter
    # 即視為未完整設定，受保護路由一律 fail-closed（見 security.make_require_principal）。
    # 要明確「本環境不檢查撤銷」須顯式傳入 security.NoRevocation()。
    app.state.revocation = revocation
    app.state.authz = authz
    app.state.engine = db.make_engine(dsn) if dsn else None

    @app.exception_handler(AuthError)
    async def _on_auth_error(request, exc: AuthError):  # noqa: ANN001
        status, body = security.to_problem(exc.code, security.new_trace_id())
        return JSONResponse(status_code=status, content=body, media_type="application/problem+json")

    @app.get("/health/live")
    def live():
        return {"status": "ok", "time": _now_iso()}

    @app.get("/health/ready")
    def ready():
        # F1 修補：未完整設定（auth/secrets/revocation/authz/engine 任一缺）的入口殼
        # 不得假裝就緒；回 503 degraded，避免被誤當可服務的正式入口。
        checks = {}
        status = "ok"
        http_status = 200
        missing = [
            name for name, val in (
                ("auth", app.state.auth), ("secrets", app.state.secrets),
                ("revocation", app.state.revocation), ("authz", app.state.authz),
                ("engine", app.state.engine),
            ) if val is None
        ]
        if missing:
            checks["config"] = "missing: " + ",".join(missing)
            status = "degraded"
            http_status = 503
        if app.state.engine is not None:
            try:
                from sqlalchemy import text
                with app.state.engine.connect() as conn:
                    conn.execute(text("SELECT 1"))
                checks["db"] = "ok"
            except Exception as exc:  # noqa: BLE001
                checks["db"] = "fail: %s" % type(exc).__name__
                status = "degraded"
                http_status = 503
        body = {"status": status, "time": _now_iso(), "checks": checks}
        return JSONResponse(status_code=http_status, content=body)

    require_principal = security.make_require_principal(app)

    @app.get("/v1/me")
    def get_current_user(principal: VerifiedPrincipal = Depends(require_principal)):
        if app.state.engine is None:
            raise RuntimeError("engine 未設定；create_app 需帶 dsn 才能服務 /v1/me")
        with db.request_context(app.state.engine, principal) as conn:
            current = db.load_current_user(conn, principal)
        if current is None:
            # RLS 下查不到＝此 principal 不屬當前租戶情境 → 視為無效 token（不洩漏存在與否）。
            raise AuthError(AUTH_TOKEN_INVALID, DenyReason.MALFORMED, "principal 不在當前情境")
        return current

    # PLATFORM-T05：/v1/sites（list）、/v1/assets（list/create/get/update）業務路由。
    # 受 require_principal 保護；未完整設定的入口殼經 require_principal 一律 fail-closed（401）。
    routes_resources.register_resource_routes(app, require_principal)
    routes_navigation.register_navigation_routes(app, require_principal)
    routes_inventory.register_inventory_routes(app, require_principal)
    routes_handover.register_handover_routes(app, require_principal)

    # PLATFORM-T06C：/v1/bindings（bind/terminate）。HMAC 金鑰未注入時路由自身 fail-closed（503）。
    routes_bindings.register_binding_routes(app, require_principal, app.state.bindings_hmac_key)

    # PLATFORM-T07C：/v1/observations:batch（觀測匯入）。device 不在情境→403；engine 未設→503。
    routes_observations.register_observation_routes(app, require_principal)

    # PLATFORM-T08C：/v1/positions/latest（定位查詢）。site 不在情境→403；engine 未設→503。
    routes_positions.register_position_routes(app, require_principal)

    # PLATFORM-T09B slice 2/3：/v1/sos-events（建立）、/v1/safety-events（列出/詳情）、/console/safety（dev）。
    # device/site 不在情境→403；engine 未設→503。只建立 open 事件；不含對外發送/升級/狀態轉移（紅線，另卡）。
    routes_safety.register_safety_routes(app, require_principal)

    # PLATFORM-CIVILDEF-EVAC-DEMO：民防疏散最佳化 demo（POST /v1/civildef/evac-plan）。
    # 🔴 旗標預設 off（LOC_ENABLE_CIVILDEF_DEMO=1 才註冊）；合成資料、不碰 DB/真人個資；無武器/targeting。
    routes_civildefense.register_civildefense_routes(app, require_principal)

    # PLATFORM-T11-DEV-LOGIN：dev 登入端點（GET/POST /v1/auth/dev-login*）。
    # 🔴 旗標預設 off（LOC_ENABLE_DEV_LOGIN=1 才註冊）；僅用測試 issuer 密鑰簽發示範帳號 token，正式不啟用。
    routes_auth_dev.register_dev_login_routes(app)

    return app


# 可匯入殼（無 DSN）：保留 T01 的可匯入性；正式啟動由部署時以設定建立。
app = create_app()
