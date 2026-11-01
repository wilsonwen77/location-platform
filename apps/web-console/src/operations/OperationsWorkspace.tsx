import { useState, type FormEvent } from "react";
import { InventoryExportPanel } from "../inventory/InventoryExportPanel.tsx";
import { HandoverExportPanel } from "../handover/HandoverExportPanel.tsx";
import { createHandover, createInventorySession, getHandover, getInventorySession } from "./api.ts";

export function OperationsWorkspace({ siteId, token = "" }: { siteId: string; token?: string }) {
  const [inventoryId, setInventoryId] = useState("");
  const [handoverId, setHandoverId] = useState("");
  const [result, setResult] = useState("");
  const [busy, setBusy] = useState(false);
  const [inventoryCode, setInventoryCode] = useState("");
  const [handoverCode, setHandoverCode] = useState("");
  async function load(kind: "inventory" | "handover") {
    setBusy(true); setResult("");
    try { const data = kind === "inventory" ? await getInventorySession(inventoryId, { siteId, token }) : await getHandover(handoverId, { siteId, token }); setResult(`已載入：${String(data.code ?? data.id ?? "資料")}`); }
    catch (error) { setResult(error instanceof Error ? error.message : "載入失敗"); }
    finally { setBusy(false); }
  }
  async function createInventory(event: FormEvent) {
    event.preventDefault(); setBusy(true); setResult("");
    try {
      const id = crypto.randomUUID();
      const data = await createInventorySession({ session_id: id, code: inventoryCode.trim(), scope_zone_ids: [], cutoff_at: new Date().toISOString(), created_at: new Date().toISOString(), active_assets: [], empty_scope_confirmed: true }, { siteId, token });
      setInventoryId(String(data.id ?? id)); setResult("清點草稿已建立");
    } catch (error) { setResult(error instanceof Error ? error.message : "建立清點失敗"); } finally { setBusy(false); }
  }
  async function createHandoverRecord(event: FormEvent) {
    event.preventDefault(); setBusy(true); setResult("");
    try {
      const id = crypto.randomUUID();
      const data = await createHandover({ handover_id: id, code: handoverCode.trim(), from_user_id: "00000000-0000-0000-0000-000000000001", to_user_id: "00000000-0000-0000-0000-000000000002", shift_label: "未指定", created_at: new Date().toISOString() }, { siteId, token });
      setHandoverId(String(data.id ?? id)); setResult("交接草稿已建立");
    } catch (error) { setResult(error instanceof Error ? error.message : "建立交接失敗"); } finally { setBusy(false); }
  }
  return <section className="workspace" aria-label="清點與交接作業">
    <div className="editor"><div className="section-heading"><span>資產作業</span><strong>清點／交接</strong></div>
      <form onSubmit={createInventory}><label>建立清點代碼<input required minLength={1} value={inventoryCode} onChange={(event) => setInventoryCode(event.target.value)} /></label><button type="submit" disabled={busy}>建立清點草稿</button></form>
      <label>清點編號<input value={inventoryId} onChange={(event) => setInventoryId(event.target.value)} placeholder="輸入清點 UUID" /></label>
      {inventoryId && <><button type="button" disabled={busy} onClick={() => load("inventory")}>查詢清點</button><InventoryExportPanel sessionId={inventoryId} siteId={siteId} /></>}
      <form onSubmit={createHandoverRecord}><label>建立交接代碼<input required minLength={1} value={handoverCode} onChange={(event) => setHandoverCode(event.target.value)} /></label><button type="submit" disabled={busy}>建立交接草稿</button></form>
      <label>交接編號<input value={handoverId} onChange={(event) => setHandoverId(event.target.value)} placeholder="輸入交接 UUID" /></label>
      {handoverId && <><button type="button" disabled={busy} onClick={() => load("handover")}>查詢交接</button><HandoverExportPanel handoverId={handoverId} siteId={siteId} /></>}
      {result && <p role="status">{result}</p>}
    </div>
    <aside className="flight-panel"><strong>安全提醒</strong><p>下載內容只會依目前登入者與站點權限提供，不能跨客戶讀取。</p></aside>
  </section>;
}
