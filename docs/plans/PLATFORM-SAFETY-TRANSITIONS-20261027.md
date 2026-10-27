# PLATFORM-SAFETY-TRANSITIONS 施工計畫

1. 新增不可修改的事件處理歷史表與 `safety.event.confirm` capability。
2. 把既有 domain 狀態機接到 application 與 SQL adapter，加入版本鎖、冪等與權限。
3. 掛上四個既有 HTTP 端點並維持 Problem 錯誤格式。
4. 擴充真 PostgreSQL＋HTTP 測試，先跑直接測試，再跑安全模組與契約回歸。
5. 保存證據、做集中審查、修正 Critical/Major、明確路徑 commit，最後跑 QF final gate。

回復方式：移除 0019 新增物件並還原本輪明確 commit；不得在正式資料庫直接做此回復。
