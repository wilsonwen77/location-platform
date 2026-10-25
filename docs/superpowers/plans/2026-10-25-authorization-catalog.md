# 角色管理施工順序

1. 先以單元與契約測試鎖定六範本、跨租戶拒絕、不可自批、升權核准及 If-Match。
2. 建 0017 migration：範本版本、角色修訂、核准、capability 與 RLS。
3. 完成 domain/application/SQL adapter。
4. 完成角色範本、修訂、預覽、核准、啟用、指派與撤銷 HTTP API。
5. 用拋棄式 PostgreSQL 跑真 HTTP/DB 組合測試；最後跑整合契約與 QF final gate。
