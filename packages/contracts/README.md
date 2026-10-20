# @location/contracts

Location Platform 的契約單一真相來源。此套件由 PLATFORM-T02 建立，供 Python 與 TypeScript 兩端共用。禁止手工修改任何 `generated/` 內容。

## 內容

- `openapi/base.yaml`：Location Fusion Platform V0.1 Base API。由 `scripts/generate-contracts.py` 以 `execution-spec/03_openapi.yaml` 為上游、注入 `x-error-codes` 擴充後產出。
- `openapi/safety.yaml`：Safety API Overlay。由 `scripts/generate-contracts.py` 以 `construction-blueprint/06_safety_openapi.yaml` 為上游、注入 `x-error-codes` 擴充後產出。
- `errors/catalog.yaml`：單一錯誤碼目錄。由 `construction-blueprint/07_安全感測錯誤碼與權限.md` 第 2 節彙編而來。
- `events/envelope.schema.json`：事件 envelope（JSON Schema 2020-12），固定承載平台事件匯流排所需欄位。
- `response-code-map.yaml`：OpenAPI 共用 `components.responses.*` 到錯誤碼的映射，供 generator 注入 `x-error-codes`。
- `provenance.json`：所有上游來源與產出的 SHA256 追溯紀錄。

## 禁止事項

- 禁止手改 `openapi/base.yaml`、`openapi/safety.yaml` 以及任何 `generated/` 檔；它們是 `scripts/generate-contracts.py` 的輸出。
- 禁止在 catalog 內定義未在 `response-code-map.yaml` 使用、又被標記為 `critical: true` 的錯誤碼。
- 禁止跳過 `scripts/verify-contracts.py` 的任何模式，特別是 fail-closed 的依賴檢查。

## 命令

- 產生：`python platform/scripts/generate-contracts.py`
- 驗證：`python platform/scripts/verify-contracts.py all`
- 全套契約測試：`pnpm --dir platform test:contract`

## 可追溯來源

| 用途 | 上游路徑 | 保留在 | 說明 |
|---|---|---|---|
| Base HTTP 契約 | `execution-spec/03_openapi.yaml` | `openapi/base.yaml` | 以 generator 複製並加入 `x-error-codes` |
| Safety HTTP 契約 | `construction-blueprint/06_safety_openapi.yaml` | `openapi/safety.yaml` | 以 generator 複製並加入 `x-error-codes` |
| 錯誤碼 | `construction-blueprint/07_安全感測錯誤碼與權限.md` 第 2 節 | `errors/catalog.yaml` | 以手工彙編（30 碼） |
| 事件規格 | `construction-blueprint/03_模組邊界與施工依賴DAG.md` 事件匯流排段 | `events/envelope.schema.json` | 以 JSON Schema 2020-12 固定欄位 |

所有上游 SHA256 寫入 `provenance.json`；generator 執行時會重新驗證。
