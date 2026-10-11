# 0004｜Wilson 2026-10-09 的 6 項裁定（全批）

- 狀態：accepted
- 裁定者：Wilson
- 時間：2026-10-09T19:38+08:00（台北）
- 裁定方式：Wilson 對 builder 提出的 6 件待裁定事項回覆「全批」，即全部照 builder 與 Codex 的共同建議執行

## 裁定內容

| # | 爭點 | Wilson 裁定 | 執行者 |
| --- | --- | --- | --- |
| 1 | `eslint.config.mjs` 與 `tsconfig.json` 不在 `allowedTargets` | **納入**，並重新凍結 packet | Codex controller 或 Wilson（builder 不得改 packet） |
| 2 | 驗收 `T01-A02`「符合藍圖版型」與 `allowedTargets` 文字衝突 | **維持不建立** `infra/migrations`、`infra/observability`、`docs/runbooks`、`tests/contract`、`tests/integration`、`tests/e2e`；A02 改為「符合 T01 授權子集」 | Codex controller 或 Wilson |
| 3 | 系統級工具安裝 | **授權 Python 3.14**（`uv python install 3.14`，只動使用者層）；**JDK 與 Android SDK 延到 `PLATFORM-T10`**，本輪不裝 | builder（Python 部分） |
| 4 | manifest 位置與全域 gate 的 `ROOT` 衝突 | **manifest 改放 repo 根**（`platform/`），擴張 `allowedTargets`；**不改全域 gate**（改 gate 會影響 Wilson 所有專案） | Codex controller 或 Wilson 擴張 packet 後，builder 搬檔 |
| 5 | 3 個 hook 缺陷 | **授權 builder 修 H1 與 H2**，走 QF-20 選項 A 完整流程（備份、精確 diff、結構驗證、故意違規重測、收據）；**H3 只做確診不改** | builder |
| 6 | 檢查器重寫 | **授權重寫**三個檢查器，並建立單一真相來源 `seal.json`；完成後請 Codex 再做一次窄化複驗 | builder |

## 重寫的三條硬規則（Wilson 批准的設計約束）

1. **全面移除 `shell:true`**，改 argv 陣列直接 spawn。
   解掉：C2（鎖檔可注入任意指令）、J5（Windows 不展開 `$VAR`）、PATH 劫持。
2. **所有「可替換證據來源」的入口一律刪除**：`--probe`、`--gate`、`--skip-gate` 全部移除；
   測試改用獨立的純邏輯模組，不經正式 CLI。
   解掉：C1（fixture 取代實機量測）、C3（`--gate` 指向假腳本）、N5（`--skip-gate` 後門）。
3. **每個檢查器的測試必須包含「刪掉整個欄位／換掉整個入口」這一類**，不只是「改壞內容」。
   這是 C1 的根因：builder 只測想得到的違規，沒測最便宜的違規。

## builder 不能執行的部分（邊界宣告）

裁定 1、2、4 要改的是 `D:\location\construction-blueprint\handoff\LOC-PLATFORM-PHASE1-T01.packet.json`
與 `D:\location\intents\LOC-PLATFORM-PHASE1.md`。這兩個目錄在 packet 的 `forbiddenTargets` 內，
builder 無權修改。精確的修改請求寫在
`platform/qf/handoff/PLATFORM-T01/packet-amendment-request.md`，等 Codex controller 或 Wilson 執行。

在 packet 未修訂前：
- `eslint.config.mjs` 與 `tsconfig.json` 仍會被第 0 層判為 `SCOPE-E-UNAUTHORIZED-TARGET`。
  這是正確行為，不得為了變綠而把它們加進檢查器的例外清單。
- manifest 仍留在 `qf/manifests/`，全域 gate 的 `MT_CMD_FORBIDDEN` 仍會紅。
