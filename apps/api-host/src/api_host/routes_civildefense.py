"""PLATFORM-CIVILDEF-EVAC-DEMO 民防疏散最佳化 demo 路由（PoC；旗標預設 off）。

- POST /v1/civildef/evac-plan：回確定性疏散計畫（AI 容量感知分配＋naive 就近對比＋防空容量缺口＋救難配備預置）。

純民防綠區：防災疏散／防空避難準備／救難配備最佳化；**無任何武器／火控／targeting／反擊**。
demo 資料：合成人口格點（非真人、非個資）＋既有政府開放資料避難所 geojson（唯讀）。不碰 DB、不碰真人個資、不對外發送。

🔴 旗標預設 off（LOC_ENABLE_CIVILDEF_DEMO!="1" → 路由不註冊；正式啟用待 Wilson 另授權）。
受 require_principal 保護：無/壞 token→401（fail-closed，沿用全站身分閘，身分非帳號）。
frozen intent sha256: 4b20934771f5e43473672b5de1930feb433e2f2cfede995dad2f45d4f141620f
"""
from __future__ import annotations

import os
from typing import Any, Dict

from fastapi import Depends, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from api_host import security
from modules.civildefense.application import (
    build_evac_plan, civildef_realdata_enabled, resolve_congestion, resolve_population,
)
from modules.civildefense.domain import ValidationError
from modules.identity.application import VerifiedPrincipal

# demo 參數上限（防濫用；確定性 demo，無需大規模）。
_MAX_CELLS = 500
_MAX_SHELTER_LIMIT = 1000
_MAX_SUPPLY_BUDGET = 100
_DEFAULT_SHELTER_LIMIT = 150
_DEFAULT_CELLS = 60
_DEFAULT_SUPPLY_BUDGET = 10
_DEFAULT_THREAT_RADIUS_KM = 3.0


class _DemoDataMissing(Exception):
    """demo 開放資料（避難所 geojson）不可用；路由轉為 503 fail-closed。"""


def civildef_demo_enabled() -> bool:
    """民防 demo 路由旗標：預設 off（僅 demo 環境以 LOC_ENABLE_CIVILDEF_DEMO=1 開啟）。"""
    return os.environ.get("LOC_ENABLE_CIVILDEF_DEMO") == "1"


def _problem(status: int, code: str, detail: str = "") -> JSONResponse:
    body: Dict[str, Any] = {
        "type": "about:blank", "title": code, "status": status,
        "code": code, "trace_id": security.new_trace_id(),
    }
    if detail:
        body["detail"] = detail
    return JSONResponse(status_code=status, content=body, media_type="application/problem+json")


def _bounded_int(raw: Any, default: int, lo: int, hi: int, field: str) -> int:
    if raw is None:
        return default
    # 嚴格整數：拒 bool（True/False 是 int 子類）、拒浮點/字串，避免型別混淆。
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValidationError("%s 須為整數" % field)
    if raw < lo or raw > hi:
        raise ValidationError("%s 須介於 %d..%d" % (field, lo, hi))
    return raw


def register_civildefense_routes(app, require_principal) -> None:
    """註冊民防 demo 路由；旗標 off 時不掛任何路由（正式預設不曝露）。"""
    if not civildef_demo_enabled():
        return

    # 延遲載入 demo fixture（合成人口＋讀開放資料避難所）：只在旗標開啟的 demo 環境匯入。
    from scripts.civildef_demo_fixture import centroid_threat, load_shelters, synthetic_population

    @app.post("/v1/civildef/evac-plan")
    async def evac_plan(request: Request,
                        principal: VerifiedPrincipal = Depends(require_principal)):
        # 身分閘已由 require_principal 施加（無/壞 token→401）；此端點不觸 DB、不讀真人資料。
        try:
            raw = await request.body()
        except Exception:  # noqa: BLE001
            raw = b""
        body: Dict[str, Any] = {}
        if raw:
            try:
                import json
                body = json.loads(raw)
            except Exception:  # noqa: BLE001
                return _problem(400, "VALIDATION_FAILED", "request body 非合法 JSON")
            if not isinstance(body, dict):
                return _problem(400, "VALIDATION_FAILED", "request body 須為物件")

        try:
            shelter_limit = _bounded_int(body.get("shelter_limit"), _DEFAULT_SHELTER_LIMIT,
                                         1, _MAX_SHELTER_LIMIT, "shelter_limit")
            cells_n = _bounded_int(body.get("cells"), _DEFAULT_CELLS, 1, _MAX_CELLS, "cells")
            supply_budget = _bounded_int(body.get("supply_budget"), _DEFAULT_SUPPLY_BUDGET,
                                         1, _MAX_SUPPLY_BUDGET, "supply_budget")
        except ValidationError as exc:
            return _problem(400, "VALIDATION_FAILED", str(exc))

        impact = body.get("impact")

        # 檔案 I/O（讀開放資料避難所）＋重運算皆卸載到 threadpool，避免阻塞事件迴圈（Codex round2 Minor）。
        # 缺檔/解析失敗→DemoDataMissing→503；impact 等輸入錯誤→ValidationError→400（由 build_evac_plan 驗證）。
        use_realdata = civildef_realdata_enabled()

        def _compute() -> Dict[str, Any]:
            try:
                shelters = load_shelters(limit=shelter_limit)
            except Exception as exc:  # noqa: BLE001
                raise _DemoDataMissing("避難所開放資料讀取失敗") from exc
            if not shelters:
                raise _DemoDataMissing("避難所開放資料不可用")
            imp = impact if impact is not None else centroid_threat(
                shelters, radius_km=_DEFAULT_THREAT_RADIUS_KM)
            if use_realdata:
                # 真資料路徑：WorldPop 網格人口＋壅塞模型（TDX 即時/快照/mock 分級 fallback）。
                try:
                    cells, pop_source = resolve_population(shelters, use_realdata=True)
                except Exception as exc:  # noqa: BLE001
                    raise _DemoDataMissing("真資料人口來源不可用（WorldPop）") from exc
                if not cells:
                    raise _DemoDataMissing("真資料人口格點在 bbox 內為空")
                congestion = resolve_congestion(use_realdata=True)
                plan = build_evac_plan(cells, shelters, impact=imp,
                                       supply_budget=supply_budget, congestion=congestion)
                plan["data_source"] = {"population": pop_source, "realdata": True}
                return plan
            # 旗標 off：既有合成路徑（與既有 demo payload 逐鍵逐序位元一致；不套壅塞、不加 data_source/congestion）。
            cells = synthetic_population(shelters, cells=cells_n)
            return build_evac_plan(cells, shelters, impact=imp, supply_budget=supply_budget)

        try:
            plan = await run_in_threadpool(_compute)
        except _DemoDataMissing as exc:
            return _problem(503, "DEMO_DATA_MISSING", "避難所開放資料不可用（demo fixture）：%s" % exc)
        except ValidationError as exc:
            return _problem(400, "VALIDATION_FAILED", str(exc))
        return JSONResponse(status_code=200, content=plan)
