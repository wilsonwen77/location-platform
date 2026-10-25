# 智慧定位平台（location-platform）

由我方總控、各客戶可用自己的帳號獨立營運，也能選配白牌 App 或獨立部署的智慧定位平台。
產品以 Web 平台 ＋ React Native App 為主。

## 現在的狀態：後端施工版，尚非正式產品

這個 repo 已不再只是空殼，已有可執行、可測試的後端模組，但尚未完成正式產品。

- 已完成並接線：登入驗證、ActiveContext、租戶與站點 RLS、契約產生、站點／資產／綁定／觀測／定位等施工切片。
- 高速模組工廠已接線：JSON 規格可產生 domain、application、repository、SQL、route、契約與測試骨架。
- 大樓後端已完成：查詢、新增、修改、停用、角色 capability、站點隔離與 If-Match 版本保護。
- Safety、清點交接與稽核等模組已有分階段成果；是否可交付須看各自 manifest，不可只看資料夾存在。
- 尚未完成：完整角色管理後台、全部 Web／App 畫面、3D 現場、ERP／HIS 正式整合及完整硬體韌體。
- 尚未完成：實體手機測試、真實硬體、正式主機、正式客戶資料、部署與上架。

正式產品仍未完成；每項能力以對應 manifest、測試證據及 final gate 為準。

## 高速模組工廠

| 命令 | 用途 |
| --- | --- |
| `npm run test:fast-factory` | 一次驗證權限核心、產生器、大樓單元與契約，不啟動資料庫 |
| `npm run test:fast-factory:db` | 在上述驗證後，再跑真 PostgreSQL＋HTTP 整合測試 |
| `npm run resource:scaffold -- --spec resource-specs/buildings.json --out-dir <目錄>` | 從安全 JSON 規格產生完整 CRUD 模組骨架 |

產生器輸出必須經人工／AI 審查與該資源的真資料庫測試後才能接入系統，不能因為是自動產生就直接視為完成。

## 目錄

```text
apps/        web-console / mobile-app / api-host / worker / device-simulator（空 shell）
modules/     12 個後端模組邊界，每個都是小模組（藍圖 02 §4）
packages/    workspace 契約與共用套件邊界
infra/       compose（本輪只做依賴 smoke）
docs/        decisions（本輪決策紀錄）
scripts/     工具鏈與依賴關卡腳本
tests/       toolchain（版型與版本漂移測試）
qf/          intent / manifest / evidence / handoff
```

## 根命令

| 命令 | 本輪實際狀態 |
| --- | --- |
| `pnpm bootstrap` | 可跑；install 後會跑工具鏈檢查，因版本漂移而非零 |
| `pnpm toolchain:check` | 可跑；本機必為 `TOOLCHAIN-E-DRIFT-001` 非零（刻意） |
| `pnpm lint` | 可跑 |
| `pnpm typecheck` | 可跑 |
| `pnpm test` | 可跑 |
| `pnpm test:contract` | 可跑；包含共用契約與 building 契約 |
| `npm run test:fast-factory` | 可跑；快速驗證高速模組工廠與大樓後端 |
| `npm run test:fast-factory:db` | 可跑；需要 Docker，會建立並清除隔離 PostgreSQL 測試容器 |
| `pnpm test:e2e` | `BLOCKED_UPSTREAM-E2E-001`（等 PLATFORM-T16） |
| `pnpm app:android` | `BLOCKED_DEPENDENCY-ANDROID-001`（缺 JDK／Android SDK） |
| `pnpm db:migrate` | `BLOCKED_DEPENDENCY-POSTGRES-001`（缺 PostgreSQL） |
| `pnpm compose:test` | 可跑依賴 smoke |
| `uv run pytest` | 阻塞：本機 Python 3.12.10，`requires-python >=3.14` |
| `uv run alembic upgrade head` | 阻塞：缺 PostgreSQL，且 migration 屬 PLATFORM-T03 |

這些阻塞命令都是**真實入口並誠實以非零退出**，不是永遠回傳成功的假腳本。

## 安全與語意硬規則（後續施工不得破壞）

- BLE MAC／QR 不是可信裝置身分；未確認的 Tag 能力一律 unknown。
- 裝置靜止／休眠不等於人失去活動。
- 環境／裝置溫度不等於體溫。
- `fall_suspected` 不等於醫療診斷。
- `server received` 不等於真人已看見，更不等於救援已到場。
- 桌面瀏覽器調成手機尺寸不是實體手機證據；模擬器與 fixture 不是真實硬體證據。
- 跨租戶、跨品牌、跨站點預設拒絕。

## 版本權威

`construction-blueprint/`（0.2.1）是唯一施工依據；`execution-spec/`（0.1.9）只是規劃背景。
工具版本的 required 值全部來自藍圖，`toolchain.lock.json` 另外記錄本機實測值，
兩者不符時由檢查器非零擋下，不修改規格配合本機。
