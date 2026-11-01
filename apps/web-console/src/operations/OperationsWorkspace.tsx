import { useState } from "react";
import { InventoryExportPanel } from "../inventory/InventoryExportPanel.tsx";
import { HandoverExportPanel } from "../handover/HandoverExportPanel.tsx";

export function OperationsWorkspace({ siteId }: { siteId: string }) {
  const [inventoryId, setInventoryId] = useState("");
  const [handoverId, setHandoverId] = useState("");
  return <section className="workspace" aria-label="清點與交接作業">
    <div className="editor"><div className="section-heading"><span>資產作業</span><strong>清點／交接</strong></div>
      <label>清點編號<input value={inventoryId} onChange={(event) => setInventoryId(event.target.value)} placeholder="輸入清點 UUID" /></label>
      {inventoryId && <InventoryExportPanel sessionId={inventoryId} siteId={siteId} />}
      <label>交接編號<input value={handoverId} onChange={(event) => setHandoverId(event.target.value)} placeholder="輸入交接 UUID" /></label>
      {handoverId && <HandoverExportPanel handoverId={handoverId} siteId={siteId} />}
    </div>
    <aside className="flight-panel"><strong>安全提醒</strong><p>下載內容只會依目前登入者與站點權限提供，不能跨客戶讀取。</p></aside>
  </section>;
}
