# Safety 與 Web 總控台整合 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 把既有 Safety API 成果正式收進主系統，並讓 React Web 總控台可安全讀取事件列表與詳情。

**Architecture:** 保留後端 Safety 的 `domain → application → port → SQL adapter → FastAPI route` 邊界。前端新增獨立 `safety` 模組，`App.tsx` 只負責登入情境與模組切換；Safety API client 固定同源並驗證回應，SafetyConsole 負責列表、篩選、分頁與詳情。

**Tech Stack:** Python/FastAPI/PostgreSQL/RLS；React 19/TypeScript/Vite；Node test runner；Quality Federation v8。

**Spec:** `D:/location/intents/PLATFORM-SAFETY-WEB-INTEGRATION-20261026.md`

## Global Constraints

- 只串接已存在的 GET `/v1/safety-events` 與 GET `/v1/safety-events/{eventId}`。
- Token 只放記憶體，所有 API 固定同源。
- 疑似跌倒不是診斷；伺服器收到不等於真人接案。
- 不修改 migration、不做通知／狀態轉移、不 push／部署。

## Review Focus

- 後端回傳未知事件列舉或殘缺欄位時，前端必須拒絕。
- 換 Token／登出／換租戶時，不可顯示前一位使用者的安全事件。
- 站點篩選只能使用目前登入者的站點範圍。
- 尚未完成的狀態轉移不可在 UI 形成可點擊假功能。
- 空列表、錯誤、載入中、下一頁都必須有白話狀態。

---

### Task 1: 收編原 Safety 成果

**Files:** Claude 原 Safety exact targets、`PLATFORM-T09B-SLICE2.manifest.json`

- [ ] 重跑 Safety HTTP/DB、契約及產物一致性測試。
- [ ] 核對原 manifest hash、紅線與未完成安全缺口。
- [ ] 只提交 Safety 明確檔案，不夾帶幾何／觀測／定位的時間戳變動。

### Task 2: Safety 前端模型與 API（TDD）

**Files:**
- Create: `apps/web-console/src/safety/model.ts`
- Create: `apps/web-console/src/safety/api.ts`
- Test: `apps/web-console/tests/safety-console-model.test.ts`
- Test: `apps/web-console/tests/safety-console-contract.test.mjs`

- [ ] 先寫事件正規化、白話標籤、排序／篩選、錯誤與同源契約的失敗測試。
- [ ] 確認測試因模組不存在而正確失敗。
- [ ] 實作最小模型與 API client，讓測試通過。

### Task 3: Safety 工作區與主殼接線（TDD）

**Files:**
- Create: `apps/web-console/src/safety/SafetyConsole.tsx`
- Modify: `apps/web-console/src/App.tsx`
- Modify: `apps/web-console/src/styles.css`
- Test: `apps/web-console/tests/safety-console-contract.test.mjs`

- [ ] 先寫登入後模組導覽、列表／詳情、分頁、禁止假動作的契約測試並確認失敗。
- [ ] 實作 SafetyConsole；Token 或租戶改變時以 component key 清除舊狀態。
- [ ] 加入桌面與窄螢幕樣式、鍵盤焦點與非純色狀態文字。

### Task 4: 清楚交接與整合驗證

**Files:**
- Create: `docs/handoff/SAFETY-WEB-INTEGRATION-HANDOFF.md`
- Create: `PLATFORM-SAFETY-WEB-INTEGRATION.manifest.json`
- Create: `qf/evidence/PLATFORM-SAFETY-WEB-INTEGRATION/**`

- [ ] 寫出模組圖、啟動方式、API、測試、限制、接手順序與 writer 規則。
- [ ] 跑 Web 全測試與 build、Safety HTTP/DB、契約檢查、dependency/mutation/blocked fixture。
- [ ] 做一次整合差異審查；Critical/Major 先修，Minor 入台帳。
- [ ] 跑最終品質閘門，用明確 pathspec commit，不 push／部署。
