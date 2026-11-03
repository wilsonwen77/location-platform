# 本機開發 quickstart（T15 Slice 1）

## 目的

讓新進開發者或新 session 在**本機**跑起 `api-host`（FastAPI 後端）＋ `web-console`（Vite + React 前端）＋ PostgreSQL，驗證可登入、可打 `/v1/me`。

**本文現狀：** Slice 1 只提供 env 契約（`.env.example`）與現況差距說明。**真正的「一指令跑起全套」還差一個 M 卡**（Dockerfile＋compose＋bootstrap），見下方「下一步建議」。

## 現狀差距（紅字殘留）

| 差距 | 影響 | 本 Slice 處理？ |
|---|---|---|
| 🔴 `apps/api-host/` 沒有 `Dockerfile` | 不能用 docker build 跑 | ❌（下 M 卡） |
| 🔴 `apps/api-host/src/api_host/main.py:130` 的 `app = create_app()` 是「可匯入空殼」沒帶 DSN／auth／secrets | import 得了但服務不了 /v1/me | ❌（下 M 卡） |
| 🔴 無 `docker-compose.dev.yml`（只有測試用的 `infra/compose/test.yml`） | 要手起 db、api、web 三個 process | ❌（下 M 卡） |
| 🟡 `pyproject.toml` 要 Python 3.14；本機 Codex 註解自述 3.12.10 | uv sync 失敗、`uv run` 不能用 | ❌（原案 TOOLCHAIN-E-DRIFT-001） |
| 🟡 web-console `vite.config.ts` proxy 到 `127.0.0.1:8000` 寫死（可用 `API_TARGET` env 覆蓋） | docker 內走別的 host 要改 | ✅（env 契約列入 `.env.example`） |
| 🟢 env 變數清單散落在 code 無集中文件 | 新開發者不知道要設什麼 | ✅（本 slice 建 `.env.example`） |

## 目前能做的事（本 Slice 已完成）

1. `cp platform/.env.example platform/.env` 並照註釋填值
2. 讀 `.env.example` 認識 11 個必要 env 變數
3. 等 M 卡做完後，再按本文「下一步建議」的流程啟動

## 下一步建議（M 卡要做的事）

### 需要新增的檔案

| 檔案 | 用途 |
|---|---|
| `apps/api-host/Dockerfile` | FROM python:3.14 → COPY → uv sync → CMD uvicorn |
| `apps/api-host/src/api_host/bootstrap.py` | 讀 env → 組 AuthConfig／SingleKeySecrets／NoRevocation／StaticAuthz → 呼叫 create_app(dsn=..., auth=..., ...) |
| `infra/compose/dev.yml` | db（refactor test.yml 的 db service）＋ api-host（build Dockerfile）＋ 可選 web-console dev |
| `package.json` 新 script `dev:up` | `docker compose -f infra/compose/dev.yml up --build` |

### 預計一指令流程

```bash
# 預計 M 卡做完後能這樣跑：
cp platform/.env.example platform/.env
# 編輯 .env 填入 LOC_AUTH_SECRET / LOC_BINDINGS_HMAC_KEY（用 openssl rand -base64 48 自產）
pnpm dev:up                             # 啟 db + api-host（docker）
# 另外一個 terminal：
pnpm --filter @location/web-console dev # 啟 vite dev server on 4173
```

然後打開 `http://127.0.0.1:4173`，若 `LOC_ENABLE_DEV_LOGIN=1`，`DevLoginPanel` 會顯示示範帳號可一鍵登入。

## 現在能做的驗證（Slice 1）

### env 契約完整性
```bash
cd D:/location/platform
test -f .env.example && echo "env 範本在"
# 確認列了 11 個 key
grep -c "^[A-Z_]*=" .env.example
# 應該 >= 11
```

### Python toolchain 差距
```bash
cd D:/location/platform
python --version   # 3.12.10（本機）
# pyproject.toml 要 >=3.14 → uv sync 會失敗，M 卡解
```

## 紅線（Slice 1 守住）

- 本 slice 不產生 Dockerfile／compose／bootstrap 執行物
- 本 slice 不產生真實密鑰（`.env.example` 都是示意字串）
- `.env`（真實值檔案）**已被 `.gitignore` 守住**（platform/.gitignore 第 1 行）；永遠不 commit
- 不碰正式部署、不 push、不改 identity 驗證邏輯
- 不碰 Codex 11/2 unstaged 檔
