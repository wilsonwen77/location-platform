# 免費 3D 地圖與建築資源研究

日期：2026-11-02

## 最推薦：臺北市政府官方 I3S

臺北市政府都市發展局公開三維建物 I3S 服務，官方說明為「免費介接使用」。這是線上 3D 圖磚服務，不是一次下載成單一 GLB/KMZ 檔；前端可用 CesiumJS 或 ArcGIS API 直接串流，適合先做台北101周邊展示。

- 服務入口：<https://www.historygis.udd.gov.taipei/arcgis/rest/services/Hosted/LOD1_2025/SceneServer>
- 官方免費介接說明：<https://www.gov.taipei/News_Content.aspx?n=EEC70A4186D4C828&s=06836C73D332F112>
- 歷史圖資系統說明：<https://www.historygis.udd.gov.taipei/uddweb/>
- 已下載索引：`data/government-scene-sources/downloads/taipei-udd-lod1-2025.layer-0.json`

狀態：可免費介接；需要保留官方來源與使用條款；尚未建立本機幾何快取。

## 可搭配：OpenStreetMap／OpenMapTiles

目前本機的 `taiwan.pmtiles` 已提供道路、建築輪廓、水系與地名。建築若有高度欄位，可在前端做簡化的 LOD1 拉高效果。OpenStreetMap 採 ODbL，必須顯示來源，衍生資料要遵守相同授權要求。

- 本機底圖：`apps/web-console/public/basemap/taiwan.pmtiles`
- 授權說明：<https://www.openstreetmap.org/copyright>

狀態：已下載、已接到展示頁；適合當免費底圖與低成本 3D 建築外框。

## 可研究：臺北市多維度測繪管理系統

臺北市地政局公開三維地籍建物 I3S 服務，但官方提醒商業應用模型要先聯絡管理單位取得同意。這一項適合做治理或地籍視角，不直接當成商用展示模型。

- 服務說明：<https://3d.land.gov.taipei/cadaster/Home/InformationService>

狀態：可研究介接；商業使用前需取得同意。

## 不列為免費下載

國土測繪中心 2025 3D 建物模型雖然公開介紹，但官方標示為申購資料，提供 KMZ，並非免費直接下載。台北市 LOD1 需依官方價目申購，因此暫不納入免費資源清單。

- 官方說明：<https://www.nlsc.gov.tw/En/NLSC_Content.aspx?n=2109&s=339862>

## 專案採用順序

1. 先用臺北市政府 I3S 串流做台北101周邊真實積木模型。
2. 用本機 PMTiles 當道路、地名與基本建築底圖。
3. 需要離線或正式商用模型時，再處理授權、快取與版本封存。

## 不採用的做法

- 不下載或抓取未標明授權的網路 3D 模型。
- 不把 Sketchfab、列印模型或展示網站模型直接當成商用 GIS 建築模型。
- 不把官方 I3S 的「免費介接」誤寫成「完整模型可自由下載」。
