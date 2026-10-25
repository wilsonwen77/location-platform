# 角色管理與六套權限快選：施工設計

## 白話目標

範本只是「複製起點」，不是永久綁死的角色。客戶選範本後，系統建立一份不能偷偷改寫的角色版本；先看影響，再決定是否需要第二人核准，最後才啟用。

## 六套範本

`tenant_admin`、`site_manager`、`shift_lead`、`operator`、`auditor_viewer`、`restricted_external`。最後一套預設零資料能力，必須另有具期限與目的的 AccessGrant，避免「家屬」或「承包商」光靠身分名稱就看到敏感資料。

## 安全順序

1. Token、ActiveContext 與租戶有效。
2. 操作者具有本次管理 capability。
3. 目標 tenant 等於目前 tenant；site scope 不得超出目前情境。
4. 新角色的 capability 必須是操作者可轉授能力的子集合。
5. 預覽增加能力時進入 `PENDING_APPROVAL`；不同真人以相同 content hash 核准。
6. 啟用使用 If-Match 防止兩人互蓋，更新 runtime grant，撤銷受影響使用者 Session。

## 模組邊界

- `domain.py`：只做格式、狀態、scope、hash 與白話錯誤。
- `application.py`：編排安全順序，不寫 SQL。
- `ports.py`：定義儲存介面。
- `adapters/sql.py`：PostgreSQL、RLS、不可變修訂、Session 撤銷。
- `routes_authorization.py`：HTTP 轉接；由既有 `routes_resources.py` 薄接線，避免碰撞 main.py。

## 不偷做的事

本卡不把 FeatureFlag、方案額度或角色名稱當權限；不宣稱桌面尺寸測試等於實體手機；不把 `RestrictedExternal` 變成萬用家屬權限。
