# 資產 API 權限規格

這張施工卡只做一件事：把既有資產 API 接上角色權限，避免「只要登入就能改資產」。

| API | 需要的能力 | 白話說明 |
|---|---|---|
| `GET /v1/assets` | `assets.asset.read` | 看指定站點的資產清單 |
| `GET /v1/assets/{asset_id}` | `assets.asset.read` | 看一筆資產明細 |
| `POST /v1/assets` | `assets.asset.manage` | 新增資產 |
| `PATCH /v1/assets/{asset_id}` | `assets.asset.manage` | 修改資產 |

## 判斷順序

1. 先確認登入者與目前客戶／站點情境（ActiveContext）。
2. 再確認角色是否有對應能力。
3. 最後由資料庫的 RLS（資料列隔離）限制可見客戶，並由站點範圍限制可操作位置。

查單筆資產時，系統先在隔離後的資料中尋找，再檢查該資產站點的能力。這樣別的客戶詢問一個資產編號時只會得到 `404 NOT_FOUND`，不會洩漏該資產是否存在。

## 預設結果

- 管理者：可看、可新增、可修改。
- 唯讀角色：可看，不可新增或修改。
- 沒有角色：全部資產 API 預設拒絕。
- 跨站點：回 `403 SITE_SCOPE_DENIED`。
- 跨客戶查單筆：回 `404 NOT_FOUND`。
