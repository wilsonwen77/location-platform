# ADR-0001：智慧定位平台開發政策五大支柱

- 狀態：Accepted
- 日期：2026-10-10
- 決策者：Wilson（owner）
- 執行者：claude-code-location-platform-t01（本輪 writer）
- 審查者：codex-root-location-platform-controller（跨 AI 複驗）
- 範圍：Phase 1 - Phase 3+（全 Phase 骨幹政策，所有後續任務卡都要對照本 ADR）

---

## 1. 背景

Wilson 於 2026-10-10 提出三層開發政策：

1. **地基層**：資料庫、功能規格、工具、API 設定、模型調整
2. **共通層**：人員、帳號、權限管理、設備／場域概念
3. **模組化層**：各模組獨立但合作，不會壞一個全部壞，使用者可依序開啟功能授權

此三層概念在軟體工程業界對應為 Infrastructure/Platform Layer、Identity + Core Domain、Modular Monolith，方向正確。本 ADR 補五個容易踩的雷，並轉成後續每張任務卡（PLATFORM-T02 至 T17、MODEL-T28 至 T34）可對照的執行政策。

---

## 2. 五大支柱

### 支柱一：Walking Skeleton（走動骨架）優先，避免瀑布陷阱

**規則**：Phase 1 第一條垂直切片必須端到端跑通（1 使用者 → 1 設備 → 1 場域 → 1 GPS 點），再回頭補厚每一層。

**理由**：
- 地基做半年才做模組，發現地基假設錯就整個重做。
- 本 Phase 1 已明確分地基卡（T01）、Auth/Flag 卡（預計 T04）、第一條垂直切片卡（預計 T05）。T05 完成之前，不展開 T06-T15 的業務分支。

**對應任務卡**：
- PLATFORM-T01 ← 本輪
- PLATFORM-T02（DB migration 機制 + 最小 schema）
- PLATFORM-T03（API 骨架 + health check）
- PLATFORM-T04（Auth 骨架 + Feature Flag Registry）
- PLATFORM-T05（第一條端到端 GPS 垂直切片）← Walking Skeleton 完成點

**反例警告**：不得在 T05 完成前先施工 BLE、SOS、安全事件、3D、Wi-Fi、UWB。

---

### 支柱二：DB migration 機制優先，schema 增量成長

**規則**：Phase 1 不定「完整 DB schema」。先定可擴充的最小 schema + migration 工具（Alembic 或等效）。之後每張卡增修 schema，不重新設計。

**理由**：
- 等你知道怎麼用它，才知道怎麼設計它。
- 一次定完的 schema 會在第三張業務卡踩到不符需求的瓶頸。

**實作要求**：
- PLATFORM-T02 的交付包含：Alembic 可跑、第一個 migration（最小 schema：users、tenants、audit_log 三張骨架表）、migration 失敗能回滾的證據。
- 每張業務卡的 manifest 必須在 `scope.schemaMigrations` 列出本卡新增／修改的 migration 檔。
- 禁止直接改資料庫 schema（不走 migration）。

---

### 支柱三：領域模型用 DDD Ubiquitous Language 定清楚

**規則**：「設備」「場域」「人員」「權限」「組織」等核心名詞進入 schema 之前，先用 DDD 的 Ubiquitous Language（統一語言）定清楚。建議用 Event Storming 工作坊或等效文件。

**理由**：
- 這幾個名詞是**領域模型**，不是技術基礎。
- 一旦定錯，後面每個業務模組都要改 schema、改 API、改 UI。
- 「設備」和「資產」是不是同義？「場域」是物理空間還是行政區域？「人員」和「使用者」的區別？這些答案決定 Phase 2 的 schema。

**實作要求**：
- Phase 2 第一張卡（人員/帳號/權限）之前，先出一份 `docs/domain-model/ubiquitous-language.md`，鎖定核心名詞定義、同義詞處理、邊界條件。
- 每個 bounded context 自己維護其詞彙表，跨 context 的翻譯層明確。

---

### 支柱四：權限用 RBAC + 場域邊界 ABAC

**規則**：定位系統的權限模型是 Role-Based Access Control + 場域邊界 Attribute-Based Access Control。

**理由**：
- 「這個場域、這個角色，才能看這個人的位置」= RBAC（角色）+ ABAC（場域屬性 + 關係）。
- 若 Phase 1 的 Auth 骨架沒定好，Phase 3 每個業務模組要重寫一次權限邏輯。
- 單純 RBAC 不夠（場域邊界無法表達）；單純 ABAC 太重（每個決策都要查屬性）。混合最適合。

**實作要求**：
- PLATFORM-T04 的 Auth 骨架必須提供：
  - `users`、`roles`、`permissions`、`user_roles`（RBAC 四張表）
  - `tenants`（多租戶/組織根）
  - `scope_memberships`（人 ↔ 場域 的多對多，含時效）
  - middleware 統一攔截，不散落到各模組
- 禁止在業務模組裡寫 `if user.role === 'admin'` 這類硬編碼權限邏輯。所有權限檢查都走中間層。

---

### 支柱五：Modular Monolith + Feature Flag Registry

**規則**：架構是 Modular Monolith（T01-D02 已鎖定），不是 Microservices。模組獨立 bounded context，靠事件/API 互通，不共享 DB table 給別人。功能用 Feature Flag Registry 開關，不硬編碼。

**理由**：
- Phase 1 用微服務部署和除錯都痛苦。模組化單體可以「邏輯上獨立、物理上一起部署」。
- 「使用人可以依序開啟功能授權使用」= Feature Flag。若 Phase 1 沒內建，後面每個功能都要自己寫開關 → 散亂、無法集中管理。

**實作要求**：
- 每個 module 一個 `platform/modules/<name>/` 資料夾，自帶 `README.md`、`contracts/`、`tests/`。
- 模組 A 不得 import 模組 B 的內部實作。只能透過 `platform/packages/contracts/<B>` 的公開契約。
- Feature Flag：
  - PLATFORM-T04 建立 `feature_toggles` 表 + 讀取 middleware
  - 每個業務功能註冊一個 flag
  - 預設關閉，由管理員或租戶開啟
  - 禁止在程式碼裡 `if (true) { newFeature }` 硬編碼

---

## 3. 強制紀律（跨 Phase）

每張後續任務卡的 manifest 必須回答：

1. 本卡是否服務 Walking Skeleton？若非 T05 之前的卡，是否已完成 Walking Skeleton？
2. 本卡若動 DB，是否走 migration？migration 檔列在哪？
3. 本卡新增的領域名詞是否在 Ubiquitous Language 文件登記？
4. 本卡新增的權限檢查是否走統一 middleware？
5. 本卡新增的功能是否註冊 Feature Flag？預設狀態？

任何一題答「否」的卡，不得通過 heterogeneous review。

---

## 4. 不處理的事

本 ADR**不**規定：
- 具體 DB schema 設計（屬各業務卡）
- UI/UX 設計細節（屬各卡的設計決策）
- 第三方 API 選型（屬 toolchain）
- 具體演算法（GPS、BLE 融合、SOS 判定邏輯等）

本 ADR**只**設定「跨 Phase 的政策骨幹」，為後續每張卡提供對照依據。

---

## 5. 替代方案與拒絕理由

| 替代 | 拒絕理由 |
|---|---|
| 瀑布式先完整做完地基再做模組 | 支柱一拒絕：地基錯了整個重做 |
| 一次定完 DB schema | 支柱二拒絕：等到你會用才知道怎麼設計 |
| 跳過 DDD 直接進 schema | 支柱三拒絕：領域名詞錯了整個業務邏輯要改 |
| 單純 RBAC | 支柱四拒絕：無法表達場域邊界 |
| Microservices | 支柱五拒絕：Phase 1 複雜度過高、部署痛苦 |
| 功能硬編碼開關 | 支柱五拒絕：Feature Flag 必須集中管理 |

---

## 6. 可追溯性

- 來源：Wilson 2026-10-10 三層開發政策口述
- 補強依據：Claude 2026-10-10 業界實務分析 + Wilson 同意「請你補」
- 本 ADR 寫入位置：allowedTargets `platform/docs/decisions/**` 內，不越界
- 下次審查：PLATFORM-T05 Walking Skeleton 完成時，驗證本 ADR 五支柱是否實際落地

---

## 7. 任務卡索引（規劃，待 Codex 下發）

| 卡 | 支柱 | 內容 |
|---|---|---|
| PLATFORM-T01 | 五支柱共用地基 | Repo + 工具鏈 ← 本輪 |
| PLATFORM-T02 | 支柱二 | DB migration + 最小 schema |
| PLATFORM-T03 | 支柱五 | API 骨架 + health check + 契約目錄 |
| PLATFORM-T04 | 支柱四 + 五 | Auth 骨架（RBAC + 場域 ABAC）+ Feature Flag Registry |
| PLATFORM-T05 | 支柱一 | 第一條端到端 GPS 垂直切片（Walking Skeleton 完成） |
| PLATFORM-T06+ | 支柱三 | 領域模型 Ubiquitous Language + 共通層補厚 |
| PLATFORM-T10+ | 支柱五 | 業務模組按優先序接入（BLE、SOS、安全事件…） |
| PLATFORM-T16 | 跨支柱 | 端到端 e2e 驗收 |
