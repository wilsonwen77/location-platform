# 主平台問題收斂施工計畫

**目標：** 先修可重現缺陷，再重新檢測，最後列出未完成產品功能。

## 工作 1：專案安裝與 T11 登入收斂

- 先寫 dev-login 狀態判斷測試，再修旗標關閉／代理錯誤顯示。
- 只保留 pnpm，更新 `pnpm-lock.yaml`，移除意外產生的 `package-lock.json`。
- 重跑乾淨鎖檔安裝、web 單元測試與 production build。

## 工作 2：大樓模組契約與真實版本衝突

- 先加「未加引號的 If-Match 必須拒絕」測試，再收緊 parser。
- 修 migration 驗證器順序。
- 加入「更新成功後，再拿舊版號更新」的真實 stale-version 測試。
- 跑 unit、真 PostgreSQL allow/deny/dependency/mutation。

## 工作 3：SOS／Safety 最新狀態重驗

- 先重跑現有測試，分開已修與未修項目。
- 驗證跨租戶、裝置綁定、能力與資格是兩道不同門檻。
- 保持 resolve 禁用，補齊資料庫不能直接繞過的測試。
- 只對仍可重現的缺口改碼與 migration。

## 工作 4：證據、交接與未完成清單

- 更新 manifest、commit 綁定與測試收據。
- 將兩份漂移的 re-audit 報告轉成可追蹤的修復狀態。
- 跑 final gate、secret scan、Git 狀態與交付 commit 檢查。
- 產出白話版剩餘功能清單與新進度百分比。
