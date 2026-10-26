# Web 總控台 Session 情境殼

## 白話說明

目前後端只提供「驗證已取得的 Token」，尚未提供 email／密碼換 Token 的登入 API。因此這一階段不做假的帳密登入：管理員貼入測試環境的短效 Token，頁面先呼叫 `/v1/me`，後端確認使用者、客戶與站點範圍後，才載入角色管理資料。

## 安全規則

- Token 只存在 React 記憶體，不寫 localStorage、sessionStorage 或 Cookie。
- `/v1/me` 與角色 API 都走目前網站的同源 `/v1` 路徑，不能改送到任意網址。
- 回應欄位不完整或型別錯誤時 fail-closed（保守拒絕），不把不可信資料當成登入成功。
- 登出會清除 Token、目前使用者、範本、草稿版本、影響預覽與最近指派結果。
- email/password 登入、SSO、MFA 與情境切換要等後端正式契約，不能只靠前端畫面假裝完成。
