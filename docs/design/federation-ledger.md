# 三方聯邦帳本（Federation Ledger）— 定位平台側

> 本檔為定位平台（location）對三方聯邦契約的凍結紀錄與互記帳本。
> 真實資料流不因契約凍結而開通；各 not-built 大門仍為 L 級、待 Wilson 另案授權。

## Contract B v0.1 — PLE-Q × 長照 ltcs-ng × 定位平台（三方聯邦）

| 欄位 | 值 |
|---|---|
| contract | PLEQ-LTCSNG-LOCATION-FEDERATION-CONTRACT-B |
| version | v0.1 |
| status | frozen（三方設計＋byte 級 hash 驗證一致） |
| canonical | docs/design/CONTRACT-B-federation-v0.1-canonical.txt |
| canonical sha256 | b19e6dd6cf6f10bb178adf174d759fd2a59acab98e49f2d5cb8262651b0e2752 |
| 授權 | Wilson 本人 2026-10-30「全做」於定位 session 親述 GO（三方各 session 親下 GO） |

### 三方凍結 commit 互記
| 方 | 角色 | frozen commit | 狀態 |
|---|---|---|---|
| PLE-Q | consumer（健康/遠距醫療/體感＋生物特徵權威） | 5bb606e | 🟢 已凍（Wilson 於 PLE-Q session GO） |
| 長照 ltcs-ng | FHIR hub＋人員/機構主檔＋asset_id↔subject 解析 | 41bf176 | 🟢 已凍（Wilson 2026-10-31 於長照 session 親 GO） |
| 定位平台 | 定位來源（RTLS 樓層/區域＋安全事件） | 7ef47ca | 🟢 已凍（Wilson 於定位 session「全做」GO、已 push） |

> **三方帳本全綠（2026-10-31）：Contract B v0.1 三方同步凍結完成，canonical sha256 b19e6dd6 byte 一致。** 長照 canonical 檔名為 docs/design/CONTRACT-B-location-federation-v1.0.md（其側命名），內容 byte-identical。

### 資料主權分區
- 定位/座標 → 定位平台授權
- 人員/機構主檔＋asset_id↔subject 對映 → 長照 hub 授權
- 生物特徵/體感 → PLE-Q 授權

### 範圍與紅線（重申）
- 凍結的是「文件契約」；**真實資料流待三個 not-built L 級大門**：定位 FHIR egress gateway、長照 asset_id↔subject 解析元件、SMART-OIDC＋Consent 服務——各自待 Wilson 另案授權。
- 去敏紅線：定位方不持真名、不外送原始座標流；對象 opaque（external_ref）；asset_id↔subject 解析僅在長照 hub。
- phase1 只凍 FHIR Flag 語意＋hub 路由＋帳本；Location/Observation 屬 phase2（Contract B v1.1）。
- 待 v1.1：geofence_enter、dwell 兩事件之 FHIR 碼（長照 CodeSystem 現無，走 v1.1 正式提案＋Wilson GO）。

### 自動對帳
- 三方以 canonical sha256 自動交叉核對；不一致→告警＋列差異欄位。
- 版本升版（v(n+1)）→ 三方重算 canonical → Wilson 三 session 本人 GO → 同步凍結 → 更新帳本。

### 參照
- Contract A（PLE-Q × 長照 FHIR 對映 v1.0）：frozen（pleq 0102745 / ltcs-ng 62683c3；canonical sha256 403c4046）。
- 定位方落地事件卡：subject_ref（7b86ea7）、geofence/dwell（adfc0a3）、FHIR egress（0f585e0）、dispatch（d26577e）。
