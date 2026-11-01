# 原始定位規劃與目前進度對照

## 1. 比對範圍

本次重新比對三個來源：

1. 原始 Word：`1-定位系統_Web展示與總控平台_重新規劃書_V1.0-1.docx`
2. 專案目前規格、施工卡、manifest 與測試證據
3. `D:/location/platform` 目前實際程式碼

原始 Word 的核心方向是：1 Tag + 3 Anchor/Gateway PoC、MapLibre 室內外地圖、Spatial Editor、Gateway 部署、UWB/GNSS/BLE 融合、設備中心、軌跡回放，以及六天展示版。

## 2. 白話結論

目前已完成的是後端平台骨架與安全底座，不是原始 Word 所描述的完整展示產品。

原始規劃中的「資料接收、定位資料模型、網站框架、部分地圖與事件」已有基礎；但「真實 UWB/Gateway 接入、Spatial Editor、設備部署畫面、1 Tag + 3 Gateway 展示、六天現場測試」仍未全部落地。

## 3. 逐項對照

| 原始規劃項目 | 目前狀態 | 實際判定 |
|---|---|---|
| 1 Tag + 3 Anchor/Gateway PoC | 尚未形成完整可操作展示流程 | 未完成 |
| Live Tracking | 有定位資料、最新位置與 worker，但前端不是原始展示頁 | 部分完成 |
| UWB indoor X/Y | 有定位領域與來源欄位，但沒有實體 UWB/Gateway 完整接線證據 | 部分完成 |
| GNSS fallback | 有定位來源與資料模型方向，尚未完成原始展示流程 | 部分完成 |
| BLE Tag 綁定 | 有裝置綁定後端；手機 BLE MAC 綁定尚未完成 | 部分完成 |
| MapLibre 地圖 | Web 有 MapLibre 2D 地圖 | 已完成基礎 |
| 室內平面圖 overlay | 尚未完成完整上傳、比例校正與發布流程 | 未完成 |
| Spatial Editor | 尚未完成牆、門、區域、禁區、比例尺、拖放 Gateway | 未完成 |
| Gateway Drag 與鎖定 | 後端有部分設備／位置資料，但沒有完整編輯器流程 | 未完成 |
| Site 建立 Wizard | 有站點與建築資料 API，沒有原始 Wizard 全流程 | 部分完成 |
| GPS anchor 與 local X/Y 校正 | 有定位模型欄位與場域資料基礎，沒有完整 UI／校正流程 | 部分完成 |
| Device Center | 有裝置、綁定、狀態相關後端；完整前端中心未完成 | 部分完成 |
| 設備預註冊、QR、韌體、電量 | 後端資料部分存在，沒有完整部署操作頁與實機流程 | 部分完成 |
| 即時 WebSocket/SSE | 有 worker／API 基礎，但完整即時展示流程尚未完成 | 部分完成 |
| 歷史軌跡回放 | 有定位資料與查詢基礎，原始五分鐘回放畫面未完成 | 未完成 |
| Position Debug | 後端可保存來源、品質、時間等欄位；前端 Debug 頁未完成 | 部分完成 |
| 事件與告警 | SOS、安全事件、圍籬、停留、調度後端已測試 | 已完成後端，前端部分完成 |
| Map style／Tile provider 可替換 | 方向已保留，但正式 provider 設定未完成 | 規格保留 |
| 3D 模型與樓層轉場 | 尚未施工 | 未完成 |
| 六天展示版五個畫面 | 現有 Web 只有部分安全／民防／COP 畫面，未符合原始五畫面 | 未完成 |
| 真實 BU03／ESP32 資料 | 尚無實體硬體與現場測試證據 | 外部依賴 |
| 24m 現場測試 | 沒有實體現場驗收證據 | 未完成 |

## 4. 與現行施工計畫的關係

現行模組化計畫沒有否定原始規劃，而是把原始規劃拆成可施工順序：

- 原始 Live Tracking → 共用定位與資產底座、共用地圖
- 原始 Spatial Editor → 地圖／樓層資料與後續編輯器任務
- 原始 Deployment Console → 設備預註冊、場域 Wizard、Gateway 部署任務
- 原始 BEST POSITION → 定位來源融合與 Last Known Position
- 原始 Device Center → 裝置、綁定、狀態與 App 任務
- 原始五個展示畫面 → 後續 Web 場景與展示任務

## 5. 必須補回施工計畫的原始要求

下列要求不能只留在長期規劃，必須加入第一個可操作展示版本的驗收：

1. 1 Tag + 3 Gateway 的可重現資料情境。
2. MapLibre 室內平面圖上傳與 24m 比例校正。
3. Gateway 拖放、X/Y/Z 設定與鎖定。
4. UWB → GNSS fallback → Last Known Position 的明確畫面狀態。
5. Device Center 顯示設備、電量、韌體、最後上線與綁定。
6. 五分鐘軌跡回放與 Position Debug。
7. 模擬器與實體硬體證據分開標示。

## 6. 誠實狀態

- 🟢 已有證據：後端定位資料、租戶隔離、權限、安全事件、worker、2D 民防地圖。
- 🟡 部分完成：MapLibre、裝置綁定、場域／資產 API、事件展示、FHIR。
- 🟠 等待條件：UWB/Gateway/ESP32、真實 BLE Tag、實體手機、地圖資料授權。
- 🔴 尚未完成：原始 Word 的完整 PoC 展示、Spatial Editor、部署 Wizard、五個六天畫面、24m 現場驗收、3D 與正式部署。

本文件是原始規劃與實際進度的對照證據；後續任何施工卡都必須引用本表，不能只以目前後端測試通過就宣稱原始展示版完成。
