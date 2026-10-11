# 0003｜兩個允許目標被 host intent gate 擋下的精確修復方式

- 狀態：blocked，等 Wilson 決定
- 日期：2026-10-09
- 任務：`PLATFORM-T01`

## 現象

本機 Claude Code 的 `~/.claude/hooks/pretool-intent-gate.sh`（R-INTENT-GATE）在偵測到
「寫檔動作 + L 級路徑」時，會要求目前專案已設定環境變數 `QF_INTENT_SPEC` 指向該專案自己的
frozen INTENT-SPEC。本 session 啟動時該變數為空，所以兩個本輪允許目標寫不進去：

- `platform/AGENTS.md`
- `platform/packages/contracts/**`

故意違規實證（命令與輸出）：

```text
$ cd D:/location/platform && echo "probe" > AGENTS.md
QF-INTENT-PROJECT-SPEC-UNSET: R-INTENT-GATE 開工閘：要動 L 級檔案、
但目前專案沒有設定 QF_INTENT_SPEC；禁止退回全域或其他專案 ACTIVE。
```

這是閘門正確運作的證據，不是 bug：`AGENTS.md` 與契約目錄本來就是 L 級治理／公開契約範圍。

## 已排除的錯誤做法

- 不改 `pretool-intent-gate.sh`（治理腳本，且 `qf-config-guard.mjs` 會擋）。
- 不改用 PowerShell 或其他寫檔方式繞過已失敗的閘門。
- 不把 `QF_INTENT_SPEC` 指向全域 router `~/.claude/intent-specs/ACTIVE.md`（kernel QF-04 明文禁止）。
- 不在 `D:\location` 根目錄建立專案 settings，因為那在 `platform` 之外，超出本輪 allowedTargets。

## 修復方式（需 Wilson 執行）

本專案已經有符合五要件的 frozen intent：`D:\location\intents\LOC-PLATFORM-PHASE1.md`
（`status: FROZEN_FOR_BUILD`、`riskLane: L`、`owner: Wilson`）。只要把它接到環境變數即可。

一次性設定（PowerShell）：

```powershell
setx QF_INTENT_SPEC "D:\location\intents\LOC-PLATFORM-PHASE1.md"
```

設定後**必須重開 Claude Code session**：現有 session 不會熱載入環境變數。
重開後由 Codex 以同一張 `PLATFORM-T01` packet 補發這兩個目標，或由 Wilson 指定補件任務。

## 影響

- `AGENTS.md`：產品 repo 缺少給 AI 施工者的本地規則檔。不影響 toolchain 與版型測試，
  但 packet `T01-A06` 的交付完整性少一項，必須列為殘留。
- `packages/contracts`：目錄存在但 Git 不追蹤（放不進 `.gitkeep`）。
  實際契約本來就屬 `PLATFORM-T02`，所以對後續依賴影響最小。
