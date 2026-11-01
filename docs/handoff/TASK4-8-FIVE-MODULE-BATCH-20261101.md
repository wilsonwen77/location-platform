# Task 4–8 五模組批次交接收據

日期：2026-11-01
狀態：FOUNDATION_BATCH_COMPLETE_AND_STOP
Commit：待本批次驗收後提交

## 本批次完成

### Task 4：資產清點、歸位與班別交接

- `modules/inventory/application.py` 將清點建立、分類、覆核、結案導向既有 domain。
- `modules/handover/application.py` 將交接建立、提交、接受導向既有 domain。
- 保留既有「差異要說明、接受者要授權、版本衝突要擋下」規則。

### Task 5：手機定位、BLE、GPS、SOS

- 建立 `LocationPort`、`BleScannerPort`、`OfflineQueuePort`。
- GPS／BLE 回傳保留 `simulated` 或 `hardwareVerified`。
- 權限被拒絕時不讀取定位。
- SOS 可以先進離線佇列，並保留來源與證據等級。

### Task 6：場景設定

- 建立醫院、長照、工廠、辦公室、園區、民防六種場景設定。
- 場景只改變畫面面板與功能旗標，不改變後端權限。

### Task 7：3D 視覺層基礎

- 建立 3D 開關、減少動態、資產未就緒時回退 2D 的模型。
- 沒有 3D 資產或使用者選擇減少動畫時，不會硬播動畫。

### Task 8：批次交接

- 本文件記錄五模組的邊界、測試與未完成事項。
- 沒有新增資料庫破壞性操作、正式部署、DNS 或真機宣稱。

## 驗收命令與結果

- Python inventory/handover application checks：PASS。
- Python compileall：PASS。
- Mobile、scene、scene3d contract tests：6/6 PASS。
- Web console既有測試與 build：需在批次提交前再跑一次全量結果。
- Root tests：需在批次提交前再跑一次全量結果。

## 明確未完成

- Task 4 尚未接正式資料庫寫入、稽核表與 API 路由。
- Task 5 尚未接 Android 真機、BLE/GPS 原生模組；模擬測試不能當實機證據。
- Task 6 尚未把場景選擇掛到 `App.tsx` 的完整畫面路由。
- Task 7 尚未建立真正 WebGL/3D renderer，也未宣稱效能達標。
- Task 8 的全量 Quality Federation 閘門仍要用新鮮 manifest 執行；舊 T01 manifest 已知過期。
