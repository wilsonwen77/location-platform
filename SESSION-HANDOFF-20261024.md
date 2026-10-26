# Session Handoff — location-platform — 2026-10-24

軟體工程交接記錄（程式碼／資料契約／自動測試／版控；不涉其他領域）。供新 session 接手。

## Git 狀態
- repo：D:/location/platform（分支 main，未 push、未部署、無 remote）
- HEAD：`d7c3ba6`
- 本 session 已提交（舊→新）：
  - `1efdef4` M2 PLATFORM-INGEST-PARTITION-FIX（進件整批 400＋2026-12 分割）
  - `b69d04c` 卡A PLATFORM-GEOMETRY（0013 floors/zones/boundary）
  - `434dbbe` 卡B PLATFORM-ERRCODE（契約錯誤碼收錄 7 碼）
  - `b575f33` PLATFORM-ERRCODE-BEHAVIOR（行為級錯誤碼一致性測試）
  - `d7c3ba6` PLATFORM-T08-WORKER（定位 worker 接線）
- 工作區：乾淨，除 T09a 未提交檔（見下）。

## program-envelope（自動派工授權）
- 凍結意圖：`D:/location/intents/PROGRAM-ENVELOPE-LOCATION-PLATFORM-20261024.md`
- 當前 `QF_INTENT_SPEC`（D:/location/.claude/settings.local.json）指向此 envelope。
- 授權：Codex 複審 Critical=0/Major=0 後，控制 session 以明確檔案清單自動 commit、不再逐卡問 Wilson；紅線（正式部署/對外發送/真人最終決策/破壞性 DB/金流/法律隱私/架構北極星）回 Wilson。maxConcurrency 4。
- 還原測試改動一律用備份或 apply_patch，禁 git checkout/reset/stash（Wilson 2026-10-24）。

## 進行中：PLATFORM-T09A（安全事件 domain，狀態＝Codex R1 退修、未 commit）
- 檔案（未提交）：
  - `modules/safety/domain.py`（原空 shell→實作：事件生命週期狀態機純函式）
  - `tests/unit/safety/test_safety_domain.py`（純函式測試，無容器；目前 22/22）
  - `PLATFORM-T09A.manifest.json`
  - `qf/evidence/PLATFORM-T09A/**`（red/green/regression/codex-review-r1/final-gate）
- Codex R1 判定：Critical 0 / Major 3 / Minor 2 ＋ 1 項需 Wilson（收據：`qf/evidence/PLATFORM-T09A/commands/codex-review-r1.txt`）。

### Wilson 已拍板（2026-10-24）— trigger-source 列舉凍結映射
- API 輸入使用 `auto_fall`；進入 domain／資料庫時明確映射為 `auto_rule`；輸出依既有回應契約使用 `auto_rule`。
- 不修改既有 migration（0005 維持 `auto_rule` 列舉）。
- 需補：雙向契約說明＋映射測試。

### 新 session 待修清單（修完重跑 gate＋送 Codex R2；Critical=0/Major=0＋final gate 綠才用明確檔案清單 commit，不再問 Wilson；不 push／不部署／不改全域 hook）
1. M1 狀態旁路：`modules/safety/domain.py` 的 `replace_event` 由公開改為私有（`_replace_event`），僅 `apply_transition` 內用；外部無法繞過樂觀鎖＋人工確認閘。
2. M2 證據門檻：`build_event` 對 `fall_suspected`／`immobility_suspected` 依 construction-blueprint/04 §7/§8 收緊（跌倒三段證據、靜止多條件），非單筆空泛證據即放行。
3. M3 actor：`apply_transition` 的 `actor` 改收「已驗證授權情境」或明記授權驗證在 app 層、domain 僅記 actor_id（補註解/型別）。
4. m1：`resolution_code` strip 後非空（目前接受純空白）。
5. m2：補測試——完整 transition matrix、cancelled 終態再轉被擋、immobility 分支、非法 event_id、公開 helper 旁路已封。
6. trigger-source 映射：API 邊界 `auto_fall`→`auto_rule`（domain/DB），輸出 `auto_rule`；補雙向契約說明＋映射測試。
7. RED 用備份還原（禁 git checkout）；final gate 收據綁 sha256(manifest)＋交付檔 sha、最後寫入。

## 待 Wilson（非急）
- 0014 `position_estimates` DEFAULT 分割 migration：worker（T08-WORKER）上線正式前必補（殘留 R-POSITION-ESTIMATES-DEFAULT-PARTITION）。migration 屬嚴格 L、需 Wilson 凍結目標或親自建檔（envelope glob 不授權自動加 migration）。

## 後續卡序（envelope 內，非紅線自動續）
- T09a 收尾 → T09b（safety 事件 DB adapter＋HTTP 端點，含 open-dedupe 唯一、狀態轉移樂觀鎖真 DB 承重；需 Docker）→ T09c（規則 profile）。
- 紅線子卡 T09d（SOS 對外發送/升級通知）、T09e（真人最終決策）＝回 Wilson。
- 其後 backlog：T10/T11 前端、T13 audit/outbox domain、T14 i18n 等（見盤點）。

## 環境注意
- `start_session`（開子 session）在本環境被 harness 擋（夾帶自動事件的回合被判非 Wilson 本人指令）→ 本 session 全程單線序列施工；平行需 Wilson 本人在目標資料夾另開 session。
- Docker Desktop 曾當機、已恢復；容器型整合測試（T08-WORKER/T09b…）需 Docker 就緒。
- ltcs-ng 是另一條線（控制中樞 local_a03d594d），與本專案無關；其 UI 設計 token 待 location-platform 前端階段（T10/T11）再對齊、採用與否 Wilson 拍板。

## 盤點（進度概況）
- 後端 T01–T08 骨幹大致完成；T08 worker 已接線（d7c3ba6，上線前待 0014）。
- T09 安全核心進行中（T09a 退修修復中）。
- T10/T11 前端、T12 清點交接、T13 audit domain、T14 i18n、T15 部署、T16 e2e、建模線 T28–T34 未建。
</content>
