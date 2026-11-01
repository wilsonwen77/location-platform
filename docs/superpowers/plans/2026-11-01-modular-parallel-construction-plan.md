# Modular Parallel Construction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 以不重疊的模組施工線，加速完成智慧定位平台的共用底座、地圖導航、營運場景與 App，同時保持規格、權限與測試證據一致。

**Architecture:** 主控線維持共用契約、資料隔離與整合；各施工線只修改自己的 exact targets。先完成可重用的定位／資產／地圖底座，再由場景包與 App 復用，不另造第二套帳號或定位邏輯。

**Tech Stack:** Python、FastAPI、PostgreSQL/PostGIS、React + TypeScript、React Native/Expo、既有 Docker 測試環境。

**Spec:** `docs/superpowers/specs/2026-11-01-modular-parallel-construction-design.md`

## Global Constraints

- 一個檔案同一時間只有一個寫者。
- 不修改正式部署、DNS、`life.360port.top` 或對外通知。
- 不把模擬器測試寫成實體硬體測試。
- 所有租戶、站點、角色與裝置查詢維持既有 RLS／權限邊界。
- 模組完成測試、組合測試、階段情境測試分層執行。
- 每一個交付都要有明確 commit、測試輸出與剩餘風險。

## 模組邊界修正版（2026-11-01）

近期施工曾連續在 COP 畫面加入定位狀態、樓層清單與 CSV 預覽。這些小步驟測試都有通過，但若沒有模組收口，會讓功能看起來零散。因此從本段開始採用以下硬規則：

- 每一輪只能有一個「主模組」；其他模組只能修正阻塞主模組的契約，不得順手加入新功能。
- 每個工作項目先登記在本計畫的 Task 與施工卡，再開始寫程式；沒有施工卡的功能列入 backlog，不直接施工。
- 共用工具（例如 CSV 解析、匯出、匯入檢查）歸入 Task 1 共用底座，不再散落於 COP、民防或場景畫面各自重寫。
- 主模組必須完成「模組測試 → 組合測試 → 白話情境驗收」三關，才可切換下一個模組。
- 尚未完成的模組只允許留下清楚的入口或資料契約，不製作看似完成的假畫面。
- 每輪結束必須更新本計畫的進度 ledger，寫明目前主模組、已完成、未完成與下一個唯一入口。

### 目前模組收口狀態

| 模組 | 負責範圍 | 目前狀態 | 下一個允許動作 |
|---|---|---|---|
| Task 1 共用底座 | 定位、資產、CSV、權限、站點資料 | 定位／資產 API 已驗證；CSV 前端工具已建立但尚未接後端 | 完成 CSV 契約與權限邊界，再交 Task 1 驗收 |
| Task 2 地圖樓層 | 2D 地圖、室內樓層、位置狀態 | 位置狀態、樓層選擇、室內清單已完成；平面圖幾何未完成 | 只做樓層幾何資料契約與 2D 顯示，不新增 CSV 功能 |
| Task 3 導航 | 室內外路線與導航 API | 已完成（預覽版） | 先建立子施工卡與錯誤碼；正式 turn-by-turn 另案 |
| Task 4 盤點交接 | 清點、歸位、班別交接 | 已完成（核心用例） | API 持久化另列後續 |
| Task 5 App | React Native、BLE、GPS、SOS | 已完成（平台契約） | 真機 adapter 另列後續 |
| Task 6–7 場景與 3D | 場景包、3D、轉場 | 已完成（設定與降級模型） | 真正 renderer 與 App 掛載另列後續 |

本次修正版不回滾已通過的 COP 與 CSV 程式；改用模組歸屬與施工閘門，避免後續繼續零散擴張。

### 批次五模組完成制（Wilson 最新指示 2026-11-01）

- Wilson 已明確授權本輪一次處理五個模組：Task 4、Task 5、Task 6、Task 7、Task 8。
- 五個模組仍各自保留檔案邊界、測試與交接紀錄；不把它們混成一個大模組。
- 每個模組依序完成「程式 → 模組測試 → 組合測試 → 白話情境驗收」，再進入下一個模組。
- 任一模組遇到阻塞，停止該模組並記錄，不用假畫面或未驗證資料掩蓋；其餘模組只有在沒有依賴衝突時才可繼續。
- Task 8 只負責五模組批次整合、證據與交接，不新增未登記的業務功能。

## Review Focus

- 跨租戶資料：A 租戶不可看到 B 租戶的位置、資產或事件；由共用底座任務加入負向測試。
- 站點／樓層範圍：site-scoped 使用者不可讀取其他站點；由地圖與導航任務加入測試。
- 空資料與離線：沒有最新位置、沒有網路或資料延遲時，畫面必須顯示未知，不可補造位置；由定位與 App 任務加入測試。
- 權限撤銷：權限過期或撤銷後，既有 session 不可繼續操作；由共用底座回歸測試保護。
- 實體硬體界線：模擬 BLE/GPS 不得標示成實機驗證；由 App 與裝置任務加入證據欄位。

### Task 1: 共用定位與資產資料底座

**Files:**
- Modify only after task card confirmation: `modules/positioning/**`, `modules/assets/**`, `apps/api-host/src/api_host/routes_positions.py`, `apps/api-host/src/api_host/routes_resources.py`
- Shared utility target: `apps/web-console/src/shared/csv.ts`（CSV 格式、欄位檢查、匯入分類；不得由各畫面另造版本）
- Test: `tests/integration/positioning/**`, `tests/integration/assets/**`
- Evidence: `qf/evidence/LOCATION-CORE/**`

**Interfaces:**
- Consumes: existing tenant/site context, device bindings, observation ingestion.
- Produces: stable asset position read model, timestamp/accuracy/source fields, tenant/site-scoped API responses.

- [ ] Write failing tests for latest position, no-position state, stale observation and cross-tenant denial.
- [ ] Run the focused tests and confirm they fail for the missing behavior.
- [ ] Implement only the smallest domain/application/adapter/API changes needed.
- [ ] Run positioning, asset, authorization and contract tests.
- [ ] Commit only inspected core targets and record evidence.

### Task 2: 共用地圖與樓層資料

**Files:**
- Modify: `apps/web-console/src/cop/model.ts`, `apps/web-console/src/cop/api.ts`, `apps/web-console/src/cop/CopConsole.tsx`
- Add: `apps/web-console/src/cop/FloorPlan2D.tsx`（只負責已驗證樓層幾何的 2D 呈現）
- Modify: `apps/web-console/src/civildef/model.ts`, `apps/web-console/src/civildef/api.ts` only for shared map contracts
- CSV 不屬於本 Task 2；若地圖需要匯入／匯出，只能呼叫 Task 1 的 shared CSV utility。
- Test: `apps/web-console/src/**/*.test.*` or existing web test locations

**Interfaces:**
- Consumes: Task 1 asset position read model and facilities/building/floor data.
- Produces: selectable site/building/floor map state, last-known position markers, stale/unknown visual state.

- [ ] Add tests for floor selection, missing position, stale position and site-scope filtering.
- [ ] Implement 2D shared map state without adding 3D dependencies.
- [ ] Verify web unit tests, typecheck, lint and production build.
- [ ] Record 3D as a later visual layer, not as completed functionality.

### Task 3: 室內外導航最小可用流程

**Files:**
- Create or modify only after a frozen child intent: `modules/navigation/**`, `apps/api-host/src/api_host/routes_navigation.py`, `apps/web-console/src/navigation/**`
- Test: `tests/unit/navigation/**`, `tests/integration/navigation/**`

**Interfaces:**
- Consumes: building/floor geometry, asset position and destination references.
- Produces: route request, ordered path segments, unreachable/unknown response, route display model.

- [x] Define route request/response schema and error codes before implementation.
- [x] Add tests for same-floor route, cross-floor route, unreachable destination and missing position.
- [x] Implement a deterministic first version; do not claim turn-by-turn accuracy before real geometry validation.
- [x] Run module and API integration tests.

### Task 4: 資產清點、歸位與班別交接

**Files:**
- Modify: `modules/inventory/application.py`, `modules/handover/application.py`
- Add routes only in a frozen child intent: `apps/api-host/src/api_host/routes_inventory.py`, `apps/api-host/src/api_host/routes_handover.py`
- Test: `tests/unit/inventory/**`, `tests/unit/handover/**`, `tests/integration/inventory/**`, `tests/integration/handover/**`

**Interfaces:**
- Consumes: asset/device bindings, latest positions, principal/site scope.
- Produces: count session, expected/actual/reconciled state, handover record, discrepancy evidence.

- [x] Add failing tests for start session, scan/locate asset, missing asset, discrepancy and handover approval.
- [x] Implement pure application flows before adding UI.
- [x] Add domain-level discrepancy and authorization guards; persistence/idempotency remains a follow-up.
- [x] Run module tests and the core scenario: create count → create handover.

### Task 5: React Native App 基礎與 BLE/GPS 介面

**Files:**
- Modify: `apps/mobile-app/src/index.ts`
- Create: `apps/mobile-app/src/platform/**`, `apps/mobile-app/src/features/location/**`, `apps/mobile-app/src/features/sos/**`
- Test: `apps/mobile-app/src/**/*.test.*`, simulator contract tests

**Interfaces:**
- Consumes: positioning API, device binding API, safety API.
- Produces: permission-aware location service, BLE MAC binding flow, offline event queue contract.

- [x] Define platform adapter interfaces before native implementation.
- [x] Add simulator tests for GPS update, BLE bind, denied permission and offline queue.
- [x] Implement contract helpers with explicit `simulated` and `hardwareVerified` evidence flags.
- [x] Verify that simulator output is never reported as physical-device proof.

### Task 6: 場景包共用框架

**Files:**
- Create only after a frozen child intent: `apps/web-console/src/scenes/**`
- Modify: `apps/web-console/src/App.tsx` only for scene routing
- Test: scene selection and permission visibility tests

**Interfaces:**
- Consumes: shared map, navigation, assets, inventory, safety and role APIs.
- Produces: hospital, long-term-care, factory, office, campus/park and civil-defense scene configuration.

- [x] Define scene configuration schema and feature flags.
- [x] Add tests proving a scene changes presentation/configuration, not core authorization.
- [x] Implement the shared scene configuration model; UI shell mounting remains a follow-up.
- [x] Keep civil-defense as a separate scene code with shared map primitives.

### Task 7: 3D 視覺層與轉場

**Files:**
- Create only after Tasks 2 and 3 are accepted: `apps/web-console/src/scene3d/**`
- Modify: `apps/web-console/src/styles.css` and scene entry points only
- Test: render smoke test and reduced-motion fallback

**Interfaces:**
- Consumes: validated 2D map state, floor geometry and route state.
- Produces: optional 3D entrance animation, floor transition, reduced-motion and low-performance fallback.

- [x] Add a feature-flag-compatible 3D state model with default-off behavior.
- [x] Add tests for animation disabled, reduced-motion and missing 3D asset.
- [x] Keep the visual model separate from position truth and authorization.
- [x] Record bundle/frame measurement as a prerequisite before customer enablement.

### Task 8: 階段整合與交付

**Files:**
- Modify: `docs/handoff/**`, stage manifest, `qf/evidence/**`
- Do not modify unrelated module source files.

- [ ] Run all accepted module tests once.
- [ ] Run the full user scenario from binding to map, navigation, count and handover.
- [ ] Run lint, typecheck, contract verification and final quality gate.
- [ ] Record green/yellow/orange/red status, P9, four-side validation, residuals and waiting-on-Wilson count.
- [ ] Commit only explicit inspected paths; do not push or deploy.

## Handoff Rules

Each task must return: changed files, tests and exact results, commit ID, known limitations, and the next task's prerequisites. A task that lacks any of these is not accepted and remains `in progress`.

## Execution Order

本輪改採「五模組批次制」：Task 4 → Task 5 → Task 6 → Task 7 → Task 8 依序施工；每個模組仍要單獨驗收，五個全部完成後才停工回報。

Task 2 must finish before Task 3 starts. Task 3 must finish before Task 7 starts. Task 1 is the shared底座 and must be accepted before Task 4 or Task 5 starts. Task 6 depends on Tasks 2–4. Task 8 runs only after Tasks 4–7 have been individually accepted. No module may write into another module's source boundary.

## Self-Review

- Spec coverage: all five module lanes, main controller, three test levels, domain deferral and handoff rules are represented.
- Scope control: navigation, scenes and 3D are explicitly gated by child intents before new paths are created.
- Evidence: every task has focused tests and a final integration path.
- Honest limitation: no task claims physical hardware, production deployment or public DNS readiness.
