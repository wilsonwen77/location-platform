# 0002｜工具鏈漂移不放寬，由檢查器非零擋下

- 狀態：accepted
- 日期：2026-10-09
- 任務：`PLATFORM-T01`
- 權威來源：`construction-blueprint/02_技術工具鏈與專案版型.md#2`、`intents/LOC-PLATFORM-PHASE1.md#已知環境差異`

## 實測結果（2026-10-09T18:21:09+08:00）

| 工具 | 藍圖 required | 本機 observed | 狀態 |
| --- | --- | --- | --- |
| Node | 24.17.0 | 24.14.1 | DRIFT |
| pnpm | 11.4.x | 11.19.0 | DRIFT |
| Python | 3.14.8 | 3.12.10 | DRIFT |
| uv | present | 0.12.17 | OK |
| Git | present | 2.53.0 | OK |
| Docker | present | 29.5.3 | OK |
| Docker Compose | present | 5.1.4 | OK |
| Java | present | 找不到 | MISSING |
| Android SDK | present | 找不到 | MISSING |
| PostgreSQL | 18.6 | 找不到 | MISSING |
| PostGIS | 3.6.3 | 無伺服器可量測 | MISSING |

與 intent 的「已知環境差異」兩處不同，以本輪實測為準並已回報 controller：

- intent 寫「`uv` 目前啟動失敗」→ 實測 `uv 0.12.17` 可用。
- intent 寫「Docker daemon 尚未證明可用」→ 實測 `docker info` 回 ServerVersion `29.5.3`，exit 0。

## 決定

1. `toolchain.lock.json` 同時保存 `required`（藍圖值）與 `observed`（實測值），不以實測值覆蓋 required。
2. `scripts/check-toolchain.mjs` 比對兩者：漂移回 `TOOLCHAIN-E-DRIFT-001`、缺件回 `TOOLCHAIN-E-MISSING-001`、
   鎖檔判準被放寬或移除回 `TOOLCHAIN-E-LOCK-001`，一律非零。
3. `.node-version` 寫 `24.17.0`、`.python-version` 寫 `3.14.8`、`pyproject.toml` 的 `requires-python` 寫 `>=3.14`，
   全部維持藍圖值。它們目前與本機不符，這是刻意的。
4. **不設定 `package.json` 的 `packageManager` 欄位。** 藍圖 02 §1 要求固定精確 pnpm 版本，
   但寫 `pnpm@11.4.0` 會讓 corepack 嘗試改動使用者層 pnpm，寫 `pnpm@11.19.0` 等於把規格改成配合本機。
   兩者都不可接受，所以本輪留空並列為殘留；該欄位應與「安裝藍圖指定 pnpm」同一次變更一起做，
   需 Wilson 授權系統級工具變更。
5. 本輪**不**安裝 Node 24.17.0、Python 3.14.8 或 pnpm 11.4.x，也不用 `uv python install` 下載 Python 3.14，
   因為那屬系統／使用者層工具變更，packet `T01-D05` 明確未授權。

## 後果

在本機執行 `pnpm toolchain:check` **必定非零**，這是規格要求的正確行為（acceptance `T01-A03`），
不是施工失敗。測試 `tests/toolchain/toolchain.test.mjs` 以 fixture 證明相符時會回 0，
以本機 live 量測證明漂移時會非零，兩個方向都有實證。
