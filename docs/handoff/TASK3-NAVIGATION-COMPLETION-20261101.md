# Task 3 導航模組交接收據

日期：2026-11-01
狀態：COMPLETE_AND_STOP
施工範圍：只修改 `modules/navigation/**`、`apps/api-host/src/api_host/routes_navigation.py`、`apps/api-host/src/api_host/main.py` 的導航掛載，以及 `apps/web-console/src/navigation/**`；測試限定在 `tests/unit/navigation/**`、`tests/integration/navigation/**`。

## 已完成

- 定義路線請求、路段、樓層連接點、結果與錯誤碼。
- 同樓層提供確定性的預覽折線；跨樓層必須提供樓梯／電梯連接點，找不到就回 `NAVIGATION_CONNECTOR_REQUIRED`。
- 沒有起點位置回 `NAVIGATION_POSITION_UNKNOWN`。
- 新增受登入與 `facilities.building.read` 權限保護的 `POST /v1/navigation/route?site_id=<UUID>`。
- 前端新增路線契約正規化、摘要文字與同源 API 呼叫器。

## 證據

- `python tests/unit/navigation/test_domain.py`：PASS。
- `python tests/unit/navigation/test_application.py`：PASS。
- `python tests/integration/navigation/test_route_http.py`：PASS。
- `pnpm --filter @location/web-console test`：49/49 PASS。
- `pnpm test`：27/27 PASS。
- `pnpm --filter @location/web-console build`：PASS；保留既有大型 chunk 警告。
- `python -m compileall -q modules/navigation apps/api-host/src/api_host`：PASS。
- `git diff --check`：PASS。

## 明確未完成（不是偷做）

- 這是預覽路線，不是已驗證的 turn-by-turn 導航。
- 尚未接入真實障礙物、門禁、道路圖或導航引擎。
- `connectors` 目前是預覽輸入，尚未改由資料庫幾何資料自動產生。
- 沒有宣稱實體手機或硬體精度證據。

## 接手注意

下一個施工者必須先讀本收據與 Task 3 規格，再另開 Task 4 子施工卡；不要在本模組內順手加入盤點、3D、App 或 SOS 功能。
