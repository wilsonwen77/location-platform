# 高速模組工廠正式整合

## 系統入口

- `npm run test:fast-factory`：不啟動資料庫，集中跑 authorization、scaffold、building unit、building contract。
- `npm run test:fast-factory:db`：在快速驗證後，再跑真 PostgreSQL＋HTTP 測試。
- `npm run resource:scaffold -- --spec <json> --out-dir <dir>`：正式的 CRUD 骨架產生入口。
- `npm run test:contract`：同時跑共用契約與 building 契約，building 不再依賴單獨 manifest 才會被測到。

## 接線事實

1. `api_host.main.create_app()` 原本就會呼叫 `register_resource_routes()`，大樓 API 已是正式路由。
2. migration runner 依序讀取 `infra/migrations/0*.sql`，0014–0016 已在正式路徑。
3. OpenAPI 來源經 provenance 產生 Python/TypeScript models/errors。
4. README 已更新為實際施工狀態，不再宣稱 repo 沒有業務功能。

## 邊界

本整合不修改 Safety writer 檔案、不部署、不碰正式資料。角色管理 UI、權限預設組合與後續 Web 畫面另開施工卡。
