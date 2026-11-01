import { useState } from "react";
import { InventoryExportPanel } from "../inventory/InventoryExportPanel.tsx";
import { HandoverExportPanel } from "../handover/HandoverExportPanel.tsx";
import { getHandover, getInventorySession } from "./api.ts";

export function OperationsWorkspace({ siteId, token = "" }: { siteId: string; token?: string }) {
  const [inventoryId, setInventoryId] = useState("");
  const [handoverId, setHandoverId] = useState("");
  const [result, setResult] = useState("");
  const [busy, setBusy] = useState(false);
  async function load(kind: "inventory" | "handover") {
    setBusy(true); setResult("");
    try { const data = kind === "inventory" ? await getInventorySession(inventoryId, { siteId, token }) : await getHandover(handoverId, { siteId, token }); setResult(`已載入：${String(data.code ?? data.id ?? "資料")}`); }
    catch (error) { setResult(error instanceof Error ? error.message : "載入失敗"); }
    finally { setBusy(false); }
  }
  return <section className="workspace" aria-label="清點與交接作業">
    <div className="editor"><div className="section-heading"><span>資產作業</span><strong>清點／交接</strong></div>
      <label>清點編號<input value={inventoryId} onChange={(event) => setInventoryId(event.target.value)} placeholder="輸入清點 UUID" /></label>
      {inventoryId && <><button type="button" disabled={busy} onClick={() => load("inventory")}>查詢清點</button><InventoryExportPanel sessionId={inventoryId} siteId={siteId} /></>}
      <label>交接編號<input value={handoverId} onChange={(event) => setHandoverId(event.target.value)} placeholder="輸入交接 UUID" /></label>
      {handoverId && <><button type="button" disabled={busy} onClick={() => load("handover")}>查詢交接</button><HandoverExportPanel handoverId={handoverId} siteId={siteId} /></>}
      {result && <p role="status">{result}</p>}
    </div>
    <aside className="flight-panel"><strong>安全提醒</strong><p>下載內容只會依目前登入者與站點權限提供，不能跨客戶讀取。</p></aside>
  </section>;
}
