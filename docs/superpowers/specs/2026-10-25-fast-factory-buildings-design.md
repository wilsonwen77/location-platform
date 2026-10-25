# 高速模組生產線＋大樓 CRUD 試產設計

## 1. 共用權限閘門

建立最小 runtime RBAC（角色權限控制）資料表。API 每次呼叫都以已驗證 principal、tenant、site 查 DB，不信任前端傳入角色。

- 讀取：`facilities.building.read`
- 新增／修改／停用：`facilities.building.manage`
- assignment 可限定單一 site；沒有 assignment 預設拒絕。

本輪只做執行時權限，不做角色版本、升權審批與管理畫面。

## 2. 大樓 CRUD

- GET `/v1/buildings?site_id=...`
- POST `/v1/buildings`
- PATCH `/v1/buildings/{buildingId}`，要求 `If-Match: "<row_version>"`
- 停用就是 PATCH `status=inactive`；不提供 DELETE。

tenant/installation 由 DB context 寫入。site 必須同租戶、同 ActiveContext。大樓代碼在 site 內不可重複。

## 3. 模組產生器

`scripts/scaffold-resource.py --spec resource-specs/<name>.json --out-dir <temp>` 產生標準 bundle：domain、ports、application、SQL adapter、route/contract checklist 與基本測試骨架。輸入先由 JSON Schema 與程式白名單驗證；輸出確定性、不可包含任意路徑或 SQL identifier。

大樓規格作為第一份正式範例；既有 facilities 實作保持人工可讀，不在本輪強制改成 generated code。

## 4. 速度規則

- 一次批次寫入，集中跑測試。
- 一支真 DB HTTP 測試覆蓋 allow/deny/RLS/concurrency。
- 不跑無關 Safety、定位演算法或 UI 回歸。

