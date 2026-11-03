# Codex 修改紀錄｜2026-11-02

## 目的

記錄本時段 Codex 在 `D:\location\platform` 的實際修改，供後續 Claude、Codex 或其他開發者接手。本文只記錄已完成與已驗證內容，不把規劃誤寫成完成。

## 一、高雄免費 3D 資源

### 已下載

位置：`data/government-scene-sources/kaohsiung/`

- 高雄市地政多維度圖台官方頁面
- 高雄市政府 GIS 與開放圖資說明
- 高雄三維地籍建物模型說明
- 國土測繪中心多維度 3D 平台頁面
- 國土測繪中心服務規則
- 高雄 I3S Layer 4 中繼資料

### 已建立

- `data/government-scene-sources/kaohsiung.sources.json`
- `data/government-scene-sources/kaohsiung.latest-check.json`
- `data/government-scene-sources/kaohsiung/README.md`

已確認的高雄 I3S 建物服務：

`https://i3s.nlsc.gov.tw/building/i3s/SceneServer/layers/4`

## 二、政府場景來源檢查工具

修改：

- `scripts/check-government-scene-sources.mjs`
- `package.json`

### 修改內容

1. 檢查工具新增 `--manifest` 參數，可檢查不同縣市的來源清單。
2. 新增高雄檢查指令：

   `pnpm check:government-scene:kaohsiung`

3. Node 連線檢查改用系統憑證：

   `node --use-system-ca`

4. TLS 憑證錯誤會明確標示為 `tls-unverified`，不會假裝來源通過。

### 驗證結果

- 高雄來源檢查：5/5 通過
- 臺北來源檢查：通過

## 三、臺北／高雄 3D 預覽切換

修改：

- `apps/web-console/src/previews/GovernmentI3SPreview.tsx`
- `apps/web-console/src/previews/GovernmentMapPreview.tsx`
- `apps/web-console/src/previews/UIShowcaseBoard.tsx`
- `apps/web-console/tests/showcase-map-source.test.ts`

### 使用者可以做什麼

- 在 3D 預覽中切換「臺北 101」與「高雄」。
- 臺北使用臺北市政府 I3S。
- 高雄使用國土測繪中心 I3S Layer 4。
- 2D／3D 切換保留。
- 資料來源區改為同時顯示臺北與高雄狀態。

### 驗證結果

- 3D 地圖專項測試：3/3 通過
- Web Console TypeScript 檢查：通過
- Web Console 建置：成功
- 瀏覽器狀態曾確認高雄顯示「政府 3D 模型已連線」。

## 四、顧客留言快覽

修改：

- `apps/web-console/src/previews/CareOverviewPreview.tsx`
- `apps/web-console/src/styles.css`
- `apps/web-console/tests/customer-message-preview.test.ts`

### 使用者功能

1. 長照首頁「最近活動」第三欄改為「顧客最新留言快覽」。
2. 預覽文字最多 15 個字。
3. 點擊後顯示顧客留言清單並自動跳到清單位置。
4. 左側功能列新增「顧客留言」。
5. 留言清單目前仍是示範資料，尚未接後端 API。

### 驗證結果

- 顧客留言專項測試：通過
- TypeScript 檢查：通過
- Web Console 建置：成功

## 五、目前未完成與限制

- 顧客留言尚未建立正式資料表與 API。
- 尚未加入已讀、未讀、回覆與權限隔離。
- 高雄已接入官方 I3S 服務，但尚未做大範圍離線下載。
- 尚未做高雄正式效能壓力測試。
- 尚未建立本輪 commit。
- 全套 Web Console 測試仍有既有 `dev-login-model.test.ts` 失敗，與本輪 3D／留言修改無直接關係。

## 六、建議下一步

1. 建立顧客留言資料表與同源 API。
2. 將 15 字快覽改為讀取真實 API。
3. 加入租戶隔離、已讀狀態與權限測試。
4. 對高雄 I3S 做小範圍載入與效能測試。
5. 修正既有 Dev Login 測試後，再建立本輪正式 commit。

## 接手提醒

- 不要把示範留言標成正式顧客資料。
- 不要把高雄 I3S 線上串流誤稱為已完成離線下載。
- 不要移除來源網址、授權備註與檢查報告。
- 任何新的縣市都應新增自己的 `*.sources.json` 與 `*.latest-check.json`。
