# 0003｜資料庫映像固定：PostgreSQL 18.6＋PostGIS 3.6.4（digest 固定）

- 狀態：accepted
- 日期：2026-10-12
- 任務：`PLATFORM-T03-R2-DB-IMAGE-20261012`（取代原 `PLATFORM-T03-SCHEMA-RLS-20261012` 的 3.6.3 執行依賴）
- 權威來源：Wilson 2026-10-12 裁定（要求 controller 對 `BLOCKED_DATABASE_IMAGE` 作裁定並重發 T03）、`construction-blueprint/01_版本權威與施工邊界.md`（權威鏈以 Wilson 最新明確決策優先）
- 相關紀錄：`0002-toolchain-drift-not-relaxed.md`（工具鏈漂移不放寬，維持歷史）、`intents/PLATFORM-T03-R2-DB-IMAGE-20261012.md`

## 背景

原 PLATFORM-T03 施工藍圖（`construction-blueprint/02 §1`）要求 PostgreSQL `18.6` 搭配 PostGIS `3.6.3`。
接收端在 schema 施工前先解析映像，實測後證明：

1. 沒有任何可拉取的官方映像同時提供 PostgreSQL 18.6 與 PostGIS 3.6.3；專案歷史也無既有 3.6.3 digest。
   證據：`qf/evidence/PLATFORM-T03/commands/db-image-historical-search.txt`、`db-image-probe.txt`。
2. 官方 `postgis/postgis` 在 PostgreSQL 18.6 線上提供的穩定修補版是 PostGIS `3.6.4`。
3. Claude 與 Codex 分別以全新拋棄式容器實跑，皆重現 PostgreSQL `18.6`＋PostGIS `3.6.4`，exit 0。
   證據：`db-image-probe.txt`、`codex-db-image-r2-independent-probe.txt`、`r2-digest-version-probe.txt`。

## 決定

1. **執行用資料庫映像固定為**
   `postgis/postgis@sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677`。
   實測解析：`server_version=18.6`（`server_version_num=180006`）、PostGIS `extversion=3.6.4`、
   `postgis_lib_version=3.6.4`、`postgis_full_version` 回 `POSTGIS="3.6.4 94d984b" ... PGSQL="180"`。
2. **只用完整 sha256 digest 作為執行與證據依據**，不得以可漂移 tag（例如 `18-3.6`）作為執行證據；
   tag 僅供人閱讀的註解。`infra/compose/test.yml`、`toolchain.lock.json`、依賴檢查器與實際容器四者綁同一 digest。
3. **舊藍圖的 PostGIS `3.6.3` 字串標為 `superseded-for-runtime`**：
   `construction-blueprint/**` 與 `0002-toolchain-drift-not-relaxed.md` 維持原狀作為歷史證據，本輪不改寫；
   其 3.6.3 記載不再是 PLATFORM-T03 的可執行要求。
4. **PostgreSQL 18 資料目錄規則**：此映像 `PGDATA=/var/lib/postgresql/18/docker`、宣告 VOLUME 為
   `/var/lib/postgresql`。任何持久化只掛 `/var/lib/postgresql`，不得沿用舊版 `/var/lib/postgresql/data`。
   本輪測試容器使用拋棄式匿名儲存與 task-specific 名稱，不碰正式 volume。
5. 原 `BLOCKED_DATABASE_IMAGE` 阻塞留在證據鏈，R2 result receipt 標為
   `resolved-by-authorized-patch-update`，不得把舊 blocker 偽裝成成功。

## 後果

- `toolchain.lock.json` 的 `postgresql`／`postgis` 由 `MISSING` 改為 `OK`，`observed` 記容器實測值，
  `requiredSource` 改引本決定；PostgreSQL `required` 維持 `18.6`，PostGIS `required` 由 `3.6.3` 改為 `3.6.4`，
  依據為 Wilson 裁定與本決定，不是為配合本機。
- `scripts/require-dependency.mjs` 的 `database` 關卡接受 PostGIS `3.6.4`、拒絕 `3.6.3` 與其他版本；
  在 Windows 無 host `psql` 時，改以已啟動且 digest 吻合的固定映像容器完成版本與連線實測，digest 不符即非零擋下。
- 任何 schema／分區／RLS 的真實資料庫驗收，一律在此固定 digest 容器內執行。
