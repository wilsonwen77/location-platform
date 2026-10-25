# Building Read API Slice 1 Implementation Plan

> Spec: `docs/superpowers/specs/2026-10-25-building-read-api-design.md`
> Intent: `D:/location/intents/PLATFORM-BUILDINGS-READ-API-SLICE1-20261025.md`

## Global constraints

- TDD：先寫測試並確認因功能不存在而失敗，再寫最小實作。
- 不修改 `main.py` 與 safety 工作。
- 不開 building 寫入；不安裝新套件；不 commit/push/deploy。
- 測試限本功能：單元、契約、單支 HTTP+DB 整合、最後 QF gate。

## Task 1 — 契約先行

Files: `tests/contract/buildings_contract.test.mjs`、`../execution-spec/03_openapi.yaml`、`packages/contracts/provenance.json`、三個產生檔。

1. 新增契約測試，要求 Buildings tag、GET path、必要回應與 schema。
2. 執行並確認 RED（缺少 `/v1/buildings`）。
3. 修改權威 OpenAPI、更新來源 SHA-256、執行 generator。
4. 再跑契約測試與既有 contract suite，確認 GREEN。

## Task 2 — facilities 領域與應用層

Files: `tests/unit/facilities/test_buildings.py`、`modules/facilities/{domain,ports,application}.py`。

1. 測試 Building 投影、非法 UUID、站點越權、合法清單。
2. 確認 RED。
3. 實作最小 Building model、repository protocol、list_buildings use case。
4. 確認 GREEN。

## Task 3 — SQL 與 HTTP 接線

Files: `modules/facilities/adapters/sql.py`、`apps/api-host/src/api_host/routes_resources.py`、`tests/integration/facilities/verify_buildings_http_db.py`。

1. 新增真 PostgreSQL HTTP 測試，涵蓋 401、400、403、租戶隔離、排序。
2. 確認 RED（端點 404）。
3. 實作 SQL repo 與 GET route，不改 main。
4. 確認 GREEN；做一次 mutation，證明拿掉 scope 檢查會被測試抓到，隨即還原。

## Task 4 — 收尾

1. 跑單元、契約、building HTTP+DB 三組必要測試。
2. Fresh review 檢查 diff、權限、scope 與未碰 safety。
3. 產生 manifest/evidence，執行 final gate 一次。
4. 未通過就停，不宣稱完成。

