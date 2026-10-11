# ADR-0002：三層開發架構 + 10 條施工原則

- 狀態：Accepted
- 日期：2026-10-10
- 決策者：Wilson（口述三層+授權獨立；要求「不要壞一個全壞」）
- 整理者：claude-code-location-platform-t01
- 範圍：Phase 1 - Phase N 跨 Phase 骨幹（所有後續任務卡對照本 ADR）
- 上游權威：`construction-blueprint/00_INTENT_SPEC.md`、`execution-spec/00_INTENT_SPEC.md`、`定位系統_模組化規劃書_V2.1.html`

---

## 1. Wilson 的三層開發概念（口述 2026-10-10）

> 「第一層基礎工作設施比如說工具場景資料庫人員設備的基礎設定。
> 第二層基本核心供養成就是定位技術的最基礎把可以訂位的相關內容全部整理出來。
> 第三層是真的一不同的應用場景則定地出來的模組化功能。
> 每一個功能之間都是模組的概念不會壞了一個以後全部都壞掉要可以讓授權這件事情做得下去。
> 不要某個功能不能授權必須回到原始核心廠的設定他就很麻煩了。」

---

## 2. 三層架構對應規格書（實證）

### 🏗️ 第一層：基礎工作設施

| 子項 | 規格書 | 任務卡 |
|---|---|---|
| 工具鏈（Node 24 LTS/pnpm/React 19、Python 3.14/FastAPI/Expo SDK 57、PostgreSQL 18.6+PostGIS、Docker Compose） | `construction-blueprint/02_技術工具鏈與專案版型` | PLATFORM-T01 |
| 契約 shell | `construction-blueprint/03_模組邊界與施工依賴DAG` | T02 |
| Schema + RLS 預設拒絕（uuidv7、timestamptz UTC、tenants/users 多租戶） | `execution-spec/02_資料字典` | T03 |
| Auth + ActiveContext（7 角色矩陣：platform_owner/support/tenant_admin/site_manager/shift_lead/operator/viewer） | `execution-spec/06_權限矩陣` + `construction-blueprint/07` | T04 |
| 場域/資產/設備/能力（Person/Organization/Account/Group/Relationship 共用底座） | `execution-spec/15_行政人員資產社區醫療模組與工具庫` | T05 |
| 設備能力登錄（device_capabilities、能力先於資料） | `construction-blueprint/04_安全感測服務規格` + `05_安全感測資料字典` | T05-T06 |
| 跨機構多身分（同自然人多機構/品牌/租戶/場域邊界） | `intents/LOC-MULTI-IDENTITY-001` | 跨 Phase |

### 🧭 第二層：定位技術核心

| 子項 | 規格書 | 任務卡 |
|---|---|---|
| GPS 原始定位 | `execution-spec/07_定位演算法規格` position-profile/1 POC_DEFAULT | T08 |
| BLE Tag 輔助（手機 GPS 綁定 Tag） | `execution-spec/07` + BLE-associated GPS 正規化 | T06+T08 |
| Wi-Fi/UWB 介面保留（Phase 2+ 真實定位） | `execution-spec/01_施工基線與邊界` V0.1 真實/模擬邊界 | Phase 2+ |
| 位置時間序列（readings、observations batch、冪等、離線順序） | `execution-spec/09_測試案例` | T07 |
| 定位融合（Haversine/Euclidean、品質子分數、同行條件、硬性過濾、勝出來源可追溯） | `execution-spec/07` | T08 |
| 單一室內資料模型（公尺座標、穩定 ID、封閉空間、門與通行關係、樓層轉換） | `research/02_product-and-modeling-specification` REQ-001-002 | 跨 Phase |
| 離線排隊 + 冪等 + 版本衝突碼 VERSION_CONFLICT | `execution-spec/04_錯誤碼` + `09` | T07 |

### 🧩 第三層：應用場景模組化功能

| 子項 | 規格書 | 任務卡 |
|---|---|---|
| 安全感測整組（能力登錄、遙測、溫度不混用、SOS、跌倒疑似、靜止、防拆、電池、感測器健康） | `construction-blueprint/04-08` 共 5 份 | T09-T10 |
| App SOS（離線佇列、重送、server receipt ≠ 人工 ACK） | `construction-blueprint/06_safety_openapi.yaml` | T10 |
| Web 安全台 + Realtime（WebSocket/輪詢降級） | `execution-spec/05_UI線框與按鈕` W01-W12 | T11 |
| 稽核（audit log + outbox） | `construction-blueprint/09_需求追溯矩陣` | T13 |
| i18n 骨架（BCP47 五語系：zh-Hant-TW/en/ja/th/vi、版本化字典） | `execution-spec/18_獨立部署與多國語系字典規格` | T14 |
| 3D 數位現場（Three.js+R3F+Drei+GSAP、SceneComposer、GLB 優先） | `execution-spec/14_3D數位現場與視覺配置器規格` + `research/02-04` | Phase 2+ MODEL-T28-T34 |
| 多角色場域（行政/人員/資產/社區/醫療/長照/偏鄉） | `execution-spec/15_行政人員資產社區醫療` + `16_醫院長照與偏鄉照護` | Phase 2+ |
| 方案額度 + 參數中心 + 白牌發布 | `execution-spec/17_方案額度參數中心模組化權限與白牌發布規格` | Phase 2+ |
| 獨立部署（共用雲/專屬雲/客戶自架/斷網候選） | `execution-spec/18` | Phase 2+ |

### 🔒 跨層：授權獨立機制（Wilson「不壞一個全壞」）

**核心實作**：`execution-spec/17_方案額度參數中心模組化權限與白牌發布規格` 的**五名詞分離**：

| 名詞 | 作用 | 分離意義 |
|---|---|---|
| **Entitlement** | 租戶被授予什麼能力 | 用來控「這租戶**買了**什麼」 |
| **Quota** | 數量/時間/頻率限制 | 用來控「這租戶**可用多少**」（B 型寬限不中斷 SOS） |
| **Setting** | 行為參數可調 | 用來控「這租戶**怎麼用**」 |
| **FeatureFlag** | 功能開/關 | 用來控「這功能**開不開**」 |
| **ContentConfig** | 內容/文案/翻譯/範本 | 用來控「這租戶**看到什麼內容**」 |

**固定決策順序**：Entitlement → Quota → FeatureFlag → Setting → ContentConfig。

**capability 積木 + 6 組範本**：功能可以**獨立組裝/拆解**，不需要回核心場設定。

**六組權限範本**：預設常用角色組合，租戶可微調不需 Wilson 介入。

---

## 3. 10 條施工原則（跨層適用）

| # | 原則 | 落實位置 | 違反後果 |
|---|---|---|---|
| **P1** | **Walking Skeleton 優先**：先端到端 1 條垂直切片跑通（1 使用者 → 1 設備 → 1 場域 → 1 GPS 點 → App SOS → Web ACK），再補厚各層 | T01-T05 Day 1-3 | 瀑布陷阱：地基做半年發現假設錯要整個重做 |
| **P2** | **模組獨立 bounded context**：每個 modules/<name>/ 自帶 README/contracts/tests；A 不得 import B 內部，只走 packages/contracts/<B> | ADR-0001 支柱五 + 施工藍圖 03 DAG | 大泥球（Big Ball of Mud） |
| **P3** | **Feature Flag 開關**：功能註冊 flag、預設關、租戶/管理員開；禁 `if (true) {}` 硬編碼 | execution-spec/17 FeatureFlag | 散落式開關、無法集中管理 |
| **P4** | **授權粒度到單一功能**：RBAC + ABAC + scope_memberships；關一個功能不影響其他；不需回核心場設定 | execution-spec/17 五名詞分離 + 06 權限矩陣 | 回核心場 = Wilson 的禁忌 |
| **P5** | **測試先紅後綠**：每張卡先寫失敗測試再最小實作讓它綠；不以永遠成功的腳本冒充 | 施工計畫 10 Definition of Done | 假成功、下游蒙眼 |
| **P6** | **四面驗證（Allow/Deny/Dependency + L 另 Mutation）**：每張卡覆蓋；活證要故意違規被擋 | QF-07 + 施工藍圖 08 測試與驗收 | 無安全邊界 |
| **P7** | **模擬器優先、不冒充實測**：Phase 1 fixture/simulator；桌面瀏覽器調手機尺寸 **≠** 實體手機證據；server receipt **≠** 人工 ACK；跌倒疑似 **≠** 醫療診斷；裝置靜止 **≠** 人失去活動；環境溫度 **≠** 體溫 | 施工藍圖 00 紅線 + 04 安全感測 | 誤解資料語意、法律/醫療責任風險 |
| **P8** | **QF 跨 session 治理**：intent 凍結 → packet 下發 → ack → 施工 → evidence → Codex 異質複驗 → seal；唯一 writer per file | QF-02~QF-20 kernel | 多 writer 衝突、審查基線不穩 |
| **P9** | **藍圖為唯一施工入口**：construction-blueprint 為權威；execution-spec 為規劃背景只讀；衝突登錄不靜默改方向；版本漂移以 TOOLCHAIN-E-DRIFT-001 擋下 | 施工藍圖 00 + 01 + 02 | 權威分裂、方向飄移 |
| **P10** | **紅線永守**：不把跌倒疑似當醫療診斷、不保證 SOS 被真人接收、不編造硬體能力（既有 BLE Tag 未知永遠 unknown）、不冒充實體手機/真實環境、不送客戶敏感資料到第三方雲端 AI | 施工藍圖 00 + 執行規格 00 + 10 硬體韌體補強 | 法律/合規/品牌風險 |

---

## 4. Wilson 的「授權獨立」實作要點（規格書實證）

Wilson 說：「不要某個功能不能授權必須回到原始核心廠的設定他就很麻煩了。」

**實作要點**（來自 `execution-spec/17`）：

1. **Entitlement 給能力、Quota 限數量、FeatureFlag 開關**：三個名詞分離
2. **capability 積木**：功能是「積木組合」，可單獨裝/卸
3. **預設 6 組權限範本**：覆蓋常用場景，租戶**微調不需 Wilson**
4. **B 型寬限**：Quota 用完時 **SOS 不中斷**（紅線保護）
5. **ActiveContext + RLS**：所有 API 讀寫走租戶 context，不走需申請新權限路徑
6. **白牌發布治理**（V0.2-V0.3）：憑證、通道、商店資產隔離

**反模式（禁止）**：
- ❌ 一個功能的開關寫在核心 bootstrap
- ❌ 關某功能要改資料庫 schema
- ❌ 關某功能要重啟整個服務
- ❌ 關某功能要 Wilson 手動設定
- ❌ 功能間共享「全域旗標」

---

## 5. Phase 分期（規格書已鎖）

| Phase | 時長 | 內容 | 任務卡 |
|---|---|---|---|
| **Phase 1 Walking Skeleton** | 6 天 | 三層骨架 + 一條垂直切片（GPS+BLE+SOS 端到端） | PLATFORM-T01~T17 |
| **Phase 2 BLE 真實補強** | 待 Decision Gate HW/SAF 開門 | 既有 BLE Tag 真實上線 | 施工藍圖 12_決策門 |
| **Phase 3 4G 終端** | 待 Decision Gate 開門 | 自製 4G 終端 MCU/RTOS/天線 | 執行規格 10 硬體韌體 DECISION_GATE |
| **Phase 4 完整模組** | 預計 3-6 月 | 多角色場域（長照/醫療/社區/物業/建模 MODEL-T28-T34）、白牌、i18n、獨立部署 | execution-spec 14-18 + MODEL-T28-T34 |

---

## 6. 跨 Phase 強制自檢（每張卡 manifest 必填）

每張任務卡的 manifest 必須回答：

1. **本卡屬哪一層？**（1/2/3）
2. **本卡是否服務 Walking Skeleton？** 若非 T05 之前的卡、Walking Skeleton 完成了嗎？
3. **本卡動 DB 嗎？** 若動，migration 檔列在哪？
4. **本卡新增領域名詞嗎？** 是否在 Ubiquitous Language 文件登記？
5. **本卡新增權限檢查嗎？** 是否走統一 middleware（P4）？
6. **本卡新增功能嗎？** 是否註冊 Feature Flag（P3）？預設狀態？
7. **本卡授權粒度**：能單獨關閉而不影響其他功能嗎？
8. **本卡五名詞**：Entitlement / Quota / Setting / FeatureFlag / ContentConfig 哪些有變動？

任一題答「否」或「未知」的卡 → **不得通過 heterogeneous review**。

---

## 7. 不處理的事

本 ADR **不**規定：
- 具體 DB schema 設計（屬各業務卡）
- UI/UX 設計細節（屬 execution-spec/05 和各卡）
- 第三方 API 選型（屬 toolchain adopted，execution-spec/12）
- 具體演算法（GPS/BLE 融合在 execution-spec/07；SOS 判定邏輯在 construction-blueprint/04）

本 ADR **只**設定「跨層+跨 Phase 的政策骨幹」，為後續每張卡提供對照依據。

---

## 8. 與 ADR-0001 的關係

ADR-0001（五支柱）定義**全專案架構模式**：Walking Skeleton / DB Migration / DDD / RBAC+ABAC / Modular Monolith + Feature Flag。

ADR-0002（本檔）定義**三層分層** + **10 施工原則** + **授權獨立機制**。

兩者**互補不衝突**：
- ADR-0001 說「用什麼模式」
- ADR-0002 說「怎麼分三層 + 遵守什麼原則 + 怎麼授權獨立」

---

## 9. 可追溯性

- 來源：Wilson 2026-10-10 口述三層概念 + 「不壞一個全壞」+「授權獨立」
- 整合基礎：50+ 份規格書（construction-blueprint 20 + execution-spec 19 + research 5 + intents 11 + 根目錄規劃書）
- Agent 深掃：claude-code 子 agent 於 2026-10-10 返回全規格書摘要
- 寫入位置：allowedTargets `platform/docs/decisions/**` 內、不觸發 outside

---

## 10. 下次審查

- **PLATFORM-T05 Walking Skeleton 完成時**：驗證本 ADR 10 原則落實
- **Phase 2 開場時**：驗證第三層模組 Feature Flag 真的能獨立開/關
- **第一次外部客戶白牌發布時**：驗證「授權獨立」真的不需回核心場設定
