# 大樓清單 API 第一小步：設計說明

## 使用情境

使用者先選一個園區／院區（site），網頁再讀取該站點底下有哪些大樓。API 只回目前帳號被允許看到的資料。

## 本輪選擇

- 只做查詢：`GET /v1/buildings?site_id=<UUID>`。
- 回傳：`id、site_id、code、name、display_order、status`。
- 排序：先 `display_order`，相同時再依 `code`。
- 安全：JWT 決定租戶與站點範圍，request 不可指定 tenant。
- 架構：沿用 facilities 模組與既有 `routes_resources.py`，不改 API 主程式。

## 為什麼暫時不開寫入

目前執行中的角色／capability 權限尚未接好。直接開寫入會讓一般登入者也可能修改大樓，因此先完成安全的唯讀入口。新增、修改、停用等 RBAC 可用後再施工。

## 錯誤

- 400：site_id 不是 UUID。
- 401：未登入。
- 403：site_id 不在目前帳號允許的站點範圍。

## 不做

UI、3D、樓層指派、寫入、刪除、部署都不在本輪。

