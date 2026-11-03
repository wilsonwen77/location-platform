# 本機開發 quickstart（T15 Slice 2 已 ship，Slice 3 整合測另案）

## 目的

讓新進開發者或新 session 在**本機**跑起 `api-host`（FastAPI 後端）＋ PostgreSQL postgis，驗證 `/health/live` 與 `/health/ready` 真回應。
Web console（Vite + React 前端）與 `/v1/me` 真業務路由需等 Slice 3 整合測（跑 migration + seed）後才能全鏈路跑通。

## T15 進度（2026-11-03 更新）

| Slice | 狀態 | commit | 內容 |
|---|---|---|---|
| Slice 1 | ✅ 已 ship | `dc6c565` | `.env.example` 11 keys 契約 + 本 quickstart |
| Slice 2a | ✅ 已 ship | `1ce6c0d` | `bootstrap.py` 讀 env → `create_app()`；13/13 unit |
| Slice 2b | ✅ 已 ship | `5e45ee1` | `apps/api-host/Dockerfile`（python:3.14-slim）＋ `.dockerignore`；真 build 綠 |
| Slice 2c | ✅ 已 ship | `749a541` | `infra/compose/dev.yml`（db + api）；`/health/live` 真打 200 |
| **Slice 2d** | ✅ 本次 | — | 本 quickstart 更新：加 bash vs cmd 註解避坑、現狀全部反映 |
| Slice 3 | 🔴 未做 | — | migration bootstrap + seed + `/v1/me` 真打 + `/v1/auth/dev-login` 鏈路 |
| Slice 4 | 🔴 未做 | — | Python 3.14 本機 toolchain drift（TOOLCHAIN-E-DRIFT-001） |

## 一指令起全套（Slice 2 整組已可跑）

### Bash（Git Bash / WSL / Linux / macOS）

```bash
cd D:/location/platform
cp infra/compose/dev.env.sample .env
# 編輯 .env 把 LOC_AUTH_SECRET / LOC_BINDINGS_HMAC_KEY 換成 openssl rand -base64 48 的輸出
QF_LIVE_OK=1 docker compose -f infra/compose/dev.yml up -d --build
curl http://127.0.0.1:8001/health/live
curl http://127.0.0.1:8001/health/ready
```

### Windows cmd.exe

```cmd
cd /d D:\location\platform
copy infra\compose\dev.env.sample .env
rem ↑ 這才是 cmd 的註解；井號 "#" 在 cmd 不是註解、會被下一行 curl 當 URL 一部分
rem 編輯 .env 把 LOC_AUTH_SECRET / LOC_BINDINGS_HMAC_KEY 換成真實密鑰
set QF_LIVE_OK=1 && docker compose -f infra/compose/dev.yml up -d --build
curl http://127.0.0.1:8001/health/live
curl http://127.0.0.1:8001/health/ready
```

### PowerShell

```powershell
cd D:\location\platform
Copy-Item infra\compose\dev.env.sample .env
# PowerShell 的 "#" 是註解、OK。這行只是提醒：編輯 .env 換真實密鑰
$env:QF_LIVE_OK = "1"
docker compose -f infra/compose/dev.yml up -d --build
Invoke-WebRequest http://127.0.0.1:8001/health/live
Invoke-WebRequest http://127.0.0.1:8001/health/ready
```

### 預期回應

```json
{"status":"ok","time":"...+00:00"}
```

### 關 stack

```bash
QF_LIVE_OK=1 docker compose -f D:/location/platform/infra/compose/dev.yml down -v
rm -f D:/location/platform/.env
```

## 常見踩坑（記下避開）

| 踩坑 | 症狀 | 解法 |
|---|---|---|
| cmd.exe 以 `#` 當 URL | `curl http://.../live # 回 200` 跳 `curl: (3) URL rejected: No host part in the URL` + `curl: (6) Could not resolve host: xn--zbs` | cmd 不要跟 `#` 註解；註解用 `rem` 另起一行 |
| host port 8000 被佔 | compose up 看起來成功但 host port map 無效，`curl 127.0.0.1:8000` 回 404 | 本 compose 預設 host port 走 `LOC_API_PORT=8001`；若 8001 也被佔，env 另設 |
| `/health/ready` 現在 200 但代表「有 DB 連線」不代表「有 migration」 | 看到 200 不等於能打 `/v1/me` | 真業務需 Slice 3 跑 migration + seed |
| compose down 被 QF LIVE 保護閘擋 | `BLOCKED 品質聯邦 LIVE 服務保護閘` | 本輪 dev stack 非 production，指令前加 `QF_LIVE_OK=1` |
| Python 3.14 vs 本機 3.12 | 本機 `python -m pytest` 跑得起（psycopg 不是 unit 必要），但 `uv sync` 失敗 | Docker image 用 3.14；unit test 用本機 3.12 OK |

## 現在能做的驗證（含 Slice 2 整組）

### Slice 1：env 契約完整性
```bash
cd D:/location/platform
test -f .env.example && echo "env 範本在"
grep -c "^[A-Z_][A-Z_0-9]*=" .env.example   # 應 >= 11
```

### Slice 2a：bootstrap unit
```bash
cd D:/location/platform
python -m pytest tests/unit/api_host/test_bootstrap_env_contract.py -v
# 預期 13 passed
```

### Slice 2b：Docker image build + fail-closed
```bash
docker build -t loc-api-host:dev -f apps/api-host/Dockerfile .
docker run --rm --entrypoint python loc-api-host:dev -c "from api_host.bootstrap import build_app; print('OK')"
docker run --rm loc-api-host:dev   # 無 env 預期 BootstrapError exit 1
```

### Slice 2c：compose up + health 兩打
見上面「一指令起全套」。

### Python toolchain drift
```bash
python --version    # 3.12.10 本機
# pyproject.toml 要 >=3.14；本機 uv sync 不過；Dockerfile 走 python:3.14-slim 繞過
```

## 下一步（Slice 3 整合測、未做）

- 加 `scripts/run-migrations.py` 或 compose 新 `migrate` service（跑 `infra/migrations/*.sql`）
- 加 `scripts/seed-dev-login.py`（建 principal / tenant / active_context 供 dev-login）
- 真打 `POST /v1/auth/dev-login` → 取 token → `GET /v1/me` → 看 Alice 身分
- 若通過：T15 完整收口

## 紅線

- 不碰正式部署、不 push image、不打 `:latest` tag
- `.env`（真實值）**已被 `.gitignore` 守住**（platform/.gitignore 第 1 行）；永遠不 commit
- `QF_LIVE_OK=1` 只用於本輪自建的 `location-platform-dev-*`；不碰 Wilson production container（flagship60b-*／member-local-*／newsletter-dev）
- 不改 identity 驗證邏輯、不改 `create_app` 契約、不產生真實密鑰
- 不碰 Codex 11/2 unstaged 檔
