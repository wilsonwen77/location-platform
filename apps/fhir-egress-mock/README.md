# apps/fhir-egress-mock — OP-2 Phase 1 本地 FHIR Egress Mock

> **狀態**：🟡 Slice A（最小 flag_builder、2026-11-17 建立）
> **父 intent**：`intents/PLATFORM-OP2-PHASE1-LOCAL-PREP-20261116.md`
> **Slice A intent**：`intents/PLATFORM-OP2-PHASE1-SLICE-A-20261117.md`
> **性質**：本機 dev 使用、與定位核心隔離、**不對外真實發送**

## 用途

為 OP-2（PLATFORM-FHIR-EGRESS-GATEWAY）實作做本機準備：

1. `flag_builder.py`：原生 safety 事件 → FHIR R4 Flag 資源（pure function、無副作用）
2. 未來 Slice B：consent / 遮罩閘（fail-closed）
3. 未來 Slice C：Docker mock FHIR server + 4 條故意違規活證

## 紅線（父 intent 繼承）

- 🔴 不對外真實發送 FHIR（Layer 1 紅線、Wilson 本人、Phase 2）
- 🔴 不帶原始座標流
- 🔴 不外送真實身分（只送 external_ref）
- 🔴 不改定位核心 schema

## 執行

本模組**無獨立服務**、只提供 pure function 與 fixture。測試：

```bash
cd D:/location/platform
python -m pytest apps/fhir-egress-mock/tests/ -v
```
