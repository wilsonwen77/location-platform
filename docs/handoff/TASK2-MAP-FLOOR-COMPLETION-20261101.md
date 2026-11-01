# Task 2 交接紀錄：共用地圖與樓層資料

## 狀態

`COMPLETE_AND_STOP`：本模組已完成，下一個模組尚未開始。

## 已交付

- 定位顯示狀態：live、indoor、stale、unknown。
- 室內樓層選擇與室內物件清單。
- 室內樓層幾何契約：尺寸、牆線、區域與公尺座標邊界驗證。
- `GET /v1/floors/geometry?site_id=&floor_id=` 唯讀接口。
- 租戶／站點權限檢查沿用既有 `facilities.building.read` 與 RLS。
- `FloorPlan2D`：只有取得驗證後的樓層幾何才呈現牆線、區域與定位點。
- CSV 共用工具已可被畫面呼叫；CSV 正式寫入仍不屬於本模組交付。

## 驗證證據

- 網頁測試：47/47 PASS。
- 根目錄測試：27/27 PASS。
- Python floor geometry application：PASS。
- 真 PostgreSQL／FastAPI 整合：`BUILDINGS_HTTP_RESULT=29/29 PASS`。
- Repository durability preflight：PASS。
- 建置：TypeScript／Vite PASS；既有 bundle >500 kB 警告仍列為 Minor。

## 已知限制

- 資料庫目前以 zones 多邊形推導樓層顯示範圍；正式牆線資料尚未落庫，因此 API 的 `walls` 目前為空陣列。
- 導航路線、跨樓層轉場、3D 視覺層不屬 Task 2，保持停止。
- 尚無實體 UWB／BLE／GPS 證據。
- Claude Code 尚未連線，以上為 Codex 獨立施工證據。

## 下一個模組前置

只有收到下一個模組指示後，才建立 Task 3 導航施工卡；需先定義路線 request/response、錯誤碼、同樓層／跨樓層／不可達測試。
