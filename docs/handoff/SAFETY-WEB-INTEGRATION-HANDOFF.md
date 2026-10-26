# Safety 與 Web 總控台整合交接說明

> 給下一位開發者／AI：先讀完這一份，再動程式。這不是正式上線版，目前只可當本機 DEV 測試版。

## 1. 一句話說明

原本有兩塊分開的成果：

1. Claude 開發的 Safety 後端：可以建立 SOS、查安全事件清單、查單筆詳情。
2. Codex 開發的 React Web 總控台：可以驗證目前登入者並管理角色權限。

本次把兩塊接在一起。登入 Web 後，現在可以在「角色與權限」及「安全事件」兩個模組之間切換。

## 2. 現在真的可以做什麼

| 功能 | 狀態 | 白話說明 |
|---|---|---|
| 登入情境驗證 | 已接上 | Token 先交給 `/v1/me` 驗證，成功才開啟工作區。 |
| 角色與權限 | 已接上 | 保留既有角色範本、草稿、影響預覽、核准、啟用、指派與撤銷。 |
| Safety 事件列表 | 已接上 | 可依站點、事件類型、處理狀態篩選，可讀下一頁。 |
| Safety 事件詳情 | 已接上 | 顯示嚴重度、狀態、時間、工程分數與證據摘要。 |
| 建立 SOS | 後端 DEV 可測 | `/v1/sos-events` 已完成；需同時具備角色能力、有效人裝授權及必要裝置能力。正式 Web 尚不提供按鈕。 |
| 真人接案／處理／確認／結案 | 尚未施工 | 後端端點不存在，Web 不放假按鈕。 |
| SOS 對外通知／升級 | 刻意不做 | 涉及真人安全與對外動作，仍是紅線。 |

## 3. 資料怎麼走

```text
管理員瀏覽器
  ├─ GET /v1/me ───────────────> 驗證 Token、客戶、角色、站點
  ├─ GET /v1/safety-events ────> FastAPI routes_safety
  │                               └─ Safety application
  │                                  └─ SqlSafetyStore
  │                                     └─ PostgreSQL + RLS 隔離
  └─ GET /v1/safety-events/{id} -> 同一條安全資料流
```

RLS 是「資料庫列級權限」：資料庫本身會依目前客戶與站點限制可見資料，不只靠前端藏畫面。

## 4. 程式模組地圖

### 後端 Safety（Claude 原成果，已收進 Git）

| 檔案 | 責任 |
|---|---|
| `modules/safety/domain.py` | 安全事件規則與狀態機。 |
| `modules/safety/application.py` | 建立 SOS、列出事件、讀取詳情的流程。 |
| `modules/safety/ports.py` | 規定資料層必須提供哪些能力。 |
| `modules/safety/adapters/sql.py` | 把應用流程接到 PostgreSQL。 |
| `modules/safety/api.py` | 驗證游標／列舉、錯誤轉換、回應外形。 |
| `apps/api-host/src/api_host/routes_safety.py` | FastAPI 的 3 個 HTTP 入口。 |
| `apps/api-host/src/api_host/static/safety_console.html` | 僅供開發測試的舊單頁操作台。 |
| `scripts/dev_safety_console.py` | 啟動舊 DEV 操作台及測試環境。 |
| `tests/integration/safety/verify_safety_http_db.py` | 真 PostgreSQL、RLS、HTTP 與 SOS 授權的 55 項測試。 |

### React Web（本次整合）

| 檔案 | 責任 |
|---|---|
| `apps/web-console/src/App.tsx` | 登入情境與頂層模組切換；不放 Safety 業務細節。 |
| `apps/web-console/src/safety/model.ts` | Safety 型別、回應驗證、白話標籤與查詢參數。 |
| `apps/web-console/src/safety/api.ts` | 固定同源呼叫列表與詳情 API。 |
| `apps/web-console/src/safety/SafetyConsole.tsx` | 篩選、列表、分頁、詳情與錯誤提示。 |
| `apps/web-console/src/styles.css` | 角色及 Safety 共用外觀、窄螢幕版面。 |
| `apps/web-console/tests/safety-console-model.test.ts` | 正常／錯誤資料、白話安全語意與查詢測試。 |
| `apps/web-console/tests/safety-console-contract.test.mjs` | 模組依賴、同源、登入隔離、禁假按鈕與 mutation 測試。 |

## 5. API 現況

| 方法 | 路徑 | 現況 |
|---|---|---|
| POST | `/v1/sos-events` | DEV 已完成。只建立一筆 open 事件；伺服器收據不等於真人接案。 |
| GET | `/v1/safety-events` | 已完成，支援 `site_id`、`event_type`、`status`、`cursor`。 |
| GET | `/v1/safety-events/{eventId}` | 已完成，回證據摘要與轉移紀錄。 |
| POST | `:acknowledge` 等狀態操作 | 契約有規劃，但程式尚未做。 |

## 6. 本機啟動

先啟動 API（需要 Docker Desktop）：

```powershell
cd D:\location\platform
python scripts\dev_safety_console.py
```

另開終端啟動 React Web：

```powershell
cd D:\location\platform
pnpm --filter @location/web-console dev
```

開啟 `http://127.0.0.1:4173`。Vite 會把 `/v1` 轉送到 `http://127.0.0.1:8000`；前端不可加入可任意輸入的 API 網址。

目前沒有 email/password 登入頁。要貼測試環境核發的短效 Token；Token 只放頁面記憶體，重整或登出就消失。

## 7. 驗證命令

```powershell
pnpm --filter @location/web-console test
pnpm --filter @location/web-console build
python tests/integration/safety/verify_safety_http_db.py
node tests/contract/suite.test.mjs
python scripts/verify-contracts.py all
```

本次安全硬化基線：Safety 55/55、契約 23/23；Web 完整數量以最新驗證收據為準，不可只靠本文件宣稱通過。

## 8. 必須一直守住的安全語意

- `fall_suspected` 只能翻成「疑似跌倒」，不能寫「確診跌倒」。
- 溫度事件目前是環境或裝置測量，不可直接說成人體體溫。
- `SosServerReceipt` 只表示伺服器已保存，`human_acknowledged` 仍是 false。
- `engineering_score` 是工程排序分數，不是發生機率。
- 看不到事件時可回 404，避免洩漏其他客戶是否存在這筆資料。
- 前端篩選不是權限；真正權限必須留在後端、Active Context 與 RLS。

## 9. 兩個安全缺口的修補狀態

1. **跨租戶 event-id 探測已補**：`0018_safety_trigger_authorization.sql` 把事件及下游 evidence／escalation 的唯一鍵改為租戶範圍；A/B 可各自使用相同 `client_event_id`，不再從 409／201 猜到別家資料。
2. **SOS 人員與裝置授權已補**：建立前同時核對 `safety.sos.trigger_self`、有效 `sos_principal_device_grants`、登入情境中的真人 ID 與站點。`hardware_button` 另需 verified `input.sos_button`；`auto_fall` 另需 verified `motion.accelerometer`。

上述修補仍只在本機，未 push、未部署。`PLATFORM-T09B-SLICE2.manifest.json` 是歷史收據，不回寫；最新狀態以 `PLATFORM-SAFETY-HARDENING.manifest.json` 為準。

## 10. 下一位開發者建議順序

1. 先跑第 7 節全部命令，對帳目前 Git HEAD 與工作樹。
2. 先讀 `PLATFORM-SAFETY-HARDENING.manifest.json`，重跑安全測試，確認 0018 已套用且人裝授權資料已配置。
3. 再凍結事件狀態操作：真人接案 → 開始處理 → 確認真偽 → 結案；每一步要有權限、原因、版本鎖與稽核。
4. 後端狀態端點通過真庫測試後，才在 `SafetyConsole.tsx` 加操作按鈕。
5. 最後補 Web + API 的登入後瀏覽器 E2E、實體手機檢查與部署規格。

## 11. Writer 規則與禁止事項

- 一個檔案同一時間只能一位 writer。接手前先看 `git status --short`，不要覆蓋未提交內容。
- 不可用 `git reset --hard`、`git checkout --` 或 stash 清掉別人的工作。
- 新功能先凍結 intent、備份、寫會失敗的測試，再改程式。
- 不可把桌面瀏覽器縮小後的結果說成實體手機測試。
- 未經 Wilson 明確紅線授權，不 push、不部署、不發外部通知、不碰正式資料。

## 12. 追蹤座標

- Claude 原控制 Session：`8510bb60-f501-439a-ae91-1d9447ed4e9f`
- Claude Session 名稱：`Ｅ5 10-25Location-platform 新控制 Session`
- Safety 收編 commit：`df51cd4`
- 本次整合 intent：`D:/location/intents/PLATFORM-SAFETY-WEB-INTEGRATION-20261026.md`
- 本次施工計畫：`docs/superpowers/plans/2026-10-26-safety-web-integration.md`
- 原 Safety 證據：`PLATFORM-T09B-SLICE2.manifest.json`
- 新整合證據：`PLATFORM-SAFETY-WEB-INTEGRATION.manifest.json`

若要接替開發，請先只讀上述檔案並回覆：目前 HEAD、dirty files、準備修改的 exact targets、會跑的測試、仍保留的紅線。確認 writer 已交接後再寫檔。
