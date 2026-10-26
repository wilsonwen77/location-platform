# SOS 安全補強施工計畫

1. 先在真 PostgreSQL＋正式 HTTP 路徑加入兩個紅燈：跨租戶同事件編號應各自成功；同站未授權人員應被拒絕。
2. 新增 0018 migration：事件主鍵改為租戶複合主鍵；新增用途限定的人員－裝置 SOS 授權表；補 `safety.sos.trigger_self` 目錄與角色範本。
3. 在 safety application 邊界強制檢查登入人員 ID，不只在 HTTP route 檢查，避免內部呼叫繞過。
4. SQL 判斷同時核對角色能力、有效授權、站點；硬體按鈕與自動跌倒另核對 verified 裝置能力。
5. 補齊 allow/deny/dependency/mutation/blocked violation，跑模組測試、組合測試與 QF final gate。
6. 只更新新的施工收據與交接殘留；不改舊任務證據。
