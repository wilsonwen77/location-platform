# 0001｜PLATFORM-T01 實際建立範圍與刻意不建立的部分

- 狀態：accepted
- 日期：2026-10-09
- 任務：`PLATFORM-T01`
- 權威來源：`intents/LOC-PLATFORM-PHASE1.md#精確允許目標`、`construction-blueprint/02_技術工具鏈與專案版型.md#3`、`construction-blueprint/11_AI施工任務卡.md#platform-t01`

## 背景

藍圖 02 §3 的 repo 版型描述的是**整個產品最終形狀**，不是 T01 一輪要建完的東西。
packet 的 `assignment.allowedTargets` 比 §3 窄，而 `allowedTargets` 是本輪唯一授權依據。
兩者不一致時以 `allowedTargets` 為準，不自行擴張。

## 決定

本輪建立：

| 目標 | 內容 |
| --- | --- |
| 根設定 | `.gitignore`、`.gitattributes`、`.node-version`、`.python-version`、`README.md`、`package.json`、`pnpm-workspace.yaml`、`pyproject.toml`、`tsconfig.json`、`eslint.config.mjs`、`toolchain.lock.json` |
| `apps/` | 5 個空 shell：web-console、mobile-app、api-host、worker、device-simulator |
| `modules/` | 12 個模組邊界，各含 `domain.py`／`application.py`／`ports.py`／`api.py`／`adapters/`／`tests/`（藍圖 02 §4） |
| `packages/` | 5 個 workspace shell |
| `infra/compose/` | 只做依賴 smoke |
| `docs/decisions/` | 本輪決策 |
| `scripts/` | `check-toolchain.mjs`、`require-dependency.mjs` |
| `tests/toolchain/` | 版型與工具鏈測試 |
| `qf/` | intent、manifest、evidence、handoff |

**刻意不建立**（不在 `allowedTargets` 內，屬後續任務卡）：

| 未建立 | 理由與負責任務卡 |
| --- | --- |
| `infra/migrations/` | 不在本輪 allowedTargets；DB schema 與 migration 屬 `PLATFORM-T03` |
| `infra/observability/` | 不在本輪 allowedTargets；屬 `PLATFORM-T15` |
| `docs/runbooks/` | 不在本輪 allowedTargets；屬 `PLATFORM-T15` |
| `tests/contract/` | 不在本輪 allowedTargets；契約測試屬 `PLATFORM-T02` |
| `tests/integration/`、`tests/e2e/` | 不在本輪 allowedTargets；屬 `PLATFORM-T16` |
| `tests/` 下的權限／越權測試目錄 | 不在本輪 allowedTargets；屬 `PLATFORM-T03`／`PLATFORM-T04` |

## 被 host 閘門擋下、本輪無法完成的允許目標

以下兩項**在 allowedTargets 內**，但被本機 Claude Code 的 `pretool-intent-gate.sh`（R-INTENT-GATE）
擋下，因為該閘門要求專案設定 `QF_INTENT_SPEC` 才允許寫 L 級路徑，而本 session 啟動時該變數為空：

| 目標 | 閘門錯誤碼 | 擋下原因 |
| --- | --- | --- |
| `platform/AGENTS.md` | `QF-INTENT-PROJECT-SPEC-UNSET` | 檔名符合閘門的 L 級路徑樣式 |
| `platform/packages/contracts/**`（任何檔案） | `QF-INTENT-PROJECT-SPEC-UNSET` | 路徑含契約目錄，符合 L 級路徑樣式 |

目錄 `packages/contracts` 已建立，但裡面放不進任何檔案（含 `.gitkeep`），所以 Git 不會追蹤它。

**不繞過**：沒有改用別的 shell、別的寫檔方式或改寫閘門腳本。修復方式見 `0003`。
