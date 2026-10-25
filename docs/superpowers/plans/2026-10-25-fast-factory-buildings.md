# Fast Factory + Buildings CRUD Plan

1. 先寫 authorization domain 與 generator 測試並確認 RED。
2. 加 0015/0016 migrations、authorization module、generator 與 resource specs，轉 GREEN。
3. 強化 building 契約與 domain 測試，確認 POST/PATCH 在實作前 RED。
4. 批次完成 OpenAPI、產生物、facilities application/SQL/routes。
5. 更新單支 HTTP+DB 測試，涵蓋 read/manage 權限、跨 site/tenant、duplicate、If-Match、停用。
6. 集中跑 unit、generator、contract、HTTP+DB；做 dependency/mutation；自審一次；final gate 一次。

全程不改 main.py/safety，不 commit/push/deploy。

