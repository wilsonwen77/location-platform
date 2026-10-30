# Safety 後端整合交接（PLATFORM-SAFETY-WEB-INTEGRATION 後端切片）

- 版本：2026-10-31 台北　｜　作者：後端建構線（Claude Opus 4.8）
- 範圍：**後端切片**（apps/api-host safety 接線/啟動＋modules/safety 驗證＋本文件）。前端「安全事件工作區」（apps/web-console/**）由並行前端 session 負責，不在本文件。
- 交付提交：delivery（兩紅線檔）＋closure（本文件＋後端 manifest/evidence）；未 push（控制中樞統一 push）。

## 1. 現在有什麼（模組地圖）

| 層 | 檔案 | 職責 |
|---|---|---|
| HTTP 路由 | `apps/api-host/src/api_host/routes_safety.py` | 安全事件 REST 端點；per-request 情境→SqlSafetyStore；problem+json 錯誤 |
| 接線 | `apps/api-host/src/api_host/main.py:113` | `routes_safety.register_safety_routes(app, require_principal)`（正式 create_app 已掛） |
| 應用 | `modules/safety/application.py` | create_sos_event / list_safety_events / get_safety_event / apply_safety_event_action |
| 契約視圖 | `modules/safety/api.py` | 視圖轉換、problem_for、Idempotency/If-Match 驗證、錯誤碼常數 |
| 埠 | `modules/safety/ports.py` | SafetyStore 介面 |
| DB adapter | `modules/safety/adapters/sql.py` | SqlSafetyStore（FORCE RLS＋tenant-composite FK＋site-scope） |
| 領域 | `modules/safety/domain.py`（含 geofence/dispatch 切片） | 純函式生命週期/狀態機/人工確認閘/事件規則 |
| dev 操作台 | `static/safety_console.html` + `scripts/dev_safety_console.py` | 純 fetch 最小台，僅 `LOC_ENABLE_DEV_CONSOLE=1` 掛 `/console/safety` |

## 2. API（現役）

| 方法 路徑 | 說明 | 成功 | 主要拒絕 |
|---|---|---|---|
| POST `/v1/sos-events` | 建立 open SOS 事件 | 201 SosServerReceipt | 400 驗證／403 site-scope 或無能力／503 engine 未設／401 無 token |
| GET `/v1/safety-events` | 列出（site_id/event_type/status/cursor） | 200 {items,next_cursor} | 400／403 site 不在情境 |
| GET `/v1/safety-events/{id}` | 事件詳情 | 200 SafetyEventDetail | 404 不存在或不在情境 |
| POST `/v1/safety-events/{id}:acknowledge` | 人工簽收 | 200 | 400/403/404/409 |
| POST `/v1/safety-events/{id}:start-response` | 開始處置 | 200 | 同上 |
| POST `/v1/safety-events/{id}:confirm` | 人工確認分類 | 200 | 同上 |
| POST `/v1/safety-events/{id}:resolve` | **🔴 已停用** | — | **403 `SAFETY_RESOLVE_NOT_ENABLED`** |
| GET `/console/safety` | dev 操作台 | 200 HTML | 僅 `LOC_ENABLE_DEV_CONSOLE=1` |

錯誤語意：401 無 token；403 site/能力/授權；404 不存在或跨情境；409 `SAFETY_EVENT_TRANSITION_INVALID`；503 `CONFIG_MISSING`（engine 未設）；400 `VALIDATION_FAILED`。

### 🔴 resolve 停用（Wilson 2026-10-27 D-resolve=A）
`resolve` 會把事件設為不可逆終態＝「真人安全最終決策」紅線，屬 program-envelope 不做清單。現回 403 `SAFETY_RESOLVE_NOT_ENABLED`，事件停 `in_progress`、不進 `resolved`。待 Wilson 另定授權與流程才啟用。acknowledge/start-response/confirm 不受影響。

## 3. 怎麼啟動／怎麼測

啟動 dev 操作台（同源、純 fetch，不需 npm）：
```bash
LOC_ENABLE_DEV_CONSOLE=1 python scripts/dev_safety_console.py
```
後端驗證（HTTP+真庫，自管固定 digest 容器、走正式 create_app 接線）：
```bash
python tests/integration/safety/verify_safety_http_db.py
```
safety 單元＋契約回歸：
```bash
python tests/unit/safety/test_safety_domain.py
python tests/unit/safety/test_geofence.py
python tests/unit/safety/test_dispatch.py
python scripts/verify-contracts.py all
```
本卡實測（2026-10-31 本機）：verify HTTP+DB **71/71**、domain **91/91**、geofence **20/20**、dispatch **12/12**、契約 **exit0 byte-identical**。

## 4. 哪些還不能做（已知安全缺口／紅線）

- 🔴 **resolve 端點停用**（見上）——待 Wilson 另定。
- 🔴 **跨租戶 event-id 探測**：既知上線前缺口，另開硬化卡（本卡不修）。
- 🔴 **SOS self/capability 授權**：既知上線前缺口，另開硬化卡（本卡不修）。
- 不寫 `sos_transmissions`（對外發送）、不寫/執行 `safety_escalation_steps`（通知真人）、不做醫療診斷、不做狀態轉移新端點、不接真人資料/正式憑證、不改 migration/契約、不部署。

## 5. 下一張施工卡

- SOS/safety 授權硬化卡（跨租戶 event-id 探測＋SOS self/capability）——L，另開 intent。
- resolve 語意與授權（待 Wilson 定）——紅線，Wilson 拍板後另卡。
- 前端安全事件工作區（apps/web-console/**）——並行前端 session。

## 6. 一檔一 writer 規則

- 後端切片 writer＝本 session；前端 writer＝前端 session；共用 plan/manifest（`docs/superpowers/plans/2026-10-26-safety-web-integration.md`、`PLATFORM-SAFETY-WEB-INTEGRATION.manifest.json`、`PLATFORM-T09B-SLICE2.manifest.json`、`SESSION-HANDOFF-20261024.md`）由控制中樞收束。
- 本卡只動：`routes_safety.py`、`verify_safety_http_db.py`、本文件、後端 manifest（`PLATFORM-SAFETY-WEB-INTEGRATION-BACKEND.manifest.json`）、`qf/evidence/PLATFORM-SAFETY-WEB-INTEGRATION/**`。
- 同一檔同時段僅一 writer；跨界需控制中樞協調。
