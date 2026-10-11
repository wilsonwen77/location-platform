# 智慧定位平台（location-platform）

由我方總控、各客戶可用自己的帳號獨立營運，也能選配白牌 App 或獨立部署的智慧定位平台。
產品以 Web 平台 ＋ React Native App 為主。

## 現在的狀態：只完成 PLATFORM-T01 地基

這個 repo 目前**只有骨架，沒有任何業務功能**。

- 已完成：Git repo（無 remote）、模組化資料夾骨架、工具版本鎖定與漂移檢查、根命令入口、
  可建置的空 shell、allow／deny／dependency／mutation 測試、任務證據。
- 尚未完成：登入／RLS、資料庫 schema、定位、SOS、安全事件、3D、建模、ERP／HIS、醫療與長照。
- 尚未完成：實體手機測試、真實硬體、正式主機、正式客戶資料、部署與上架。

Phase 1、正式產品都**還沒完成**。後續任務卡 `PLATFORM-T02`～`PLATFORM-T17` 與
`MODEL-T28`～`MODEL-T34` 由 Codex root controller 逐張下發。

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
| `pnpm test:contract` | `BLOCKED_UPSTREAM-CONTRACT-001`（等 PLATFORM-T02） |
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
