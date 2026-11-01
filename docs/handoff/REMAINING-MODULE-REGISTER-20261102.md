# 剩餘模組登錄表（2026-11-02）

## 一、正式領域模組數

目前 `modules/` 共有 16 個正式領域模組：

assets、audit、authorization、bindings、civildefense、devices、facilities、handover、identity、ingestion、integration、inventory、navigation、positioning、safety、tenancy。

這 16 個都有程式邊界；「有程式邊界」不等於每個模組都已完成正式產品驗收。

## 二、真正尚待完成的產品工作包

目前凍結為 12 個工作包：

1. 資產清單正式查詢與選擇器
2. 人員／接收者正式查詢與選擇器
3. 清點與交接完整畫面驗收
4. React Native BLE 綁定
5. React Native GPS 輔助定位
6. SOS、離線佇列、休眠與裝置狀態
7. BLE／GPS／Wi-Fi／UWB 實體接線
8. 3D WebGL 正式渲染與效能驗證
9. 正式部署、備份、監控與回復
10. 資安、租戶隔離與壓力測試
11. 多場景與多國語言最終整合
12. 新鮮 QF 證據、異質審查與正式交付驗收

## 三、計數規則

- 問「正式模組」：答案是 16 個。
- 問「尚待完成的產品工作」：答案是 12 個工作包。
- 之前提到的 24 個，是早期粗略子模組估算，從本紀錄起不再作為正式計數。
