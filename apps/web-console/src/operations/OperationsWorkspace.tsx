import { useState, type FormEvent } from "react";
import { InventoryExportPanel } from "../inventory/InventoryExportPanel.tsx";
import { HandoverExportPanel } from "../handover/HandoverExportPanel.tsx";
import { acceptHandover, cancelHandover, cancelInventory, completeInventory, createHandover, createInventorySession, getHandover, getInventorySession, rejectHandover, reviewInventory, startInventory, submitHandover } from "./api.ts";
import { parseAssetPairs, parseHandoverItems } from "./input.ts";
import { AssetPicker } from "./AssetPicker.tsx";
import { PeoplePicker } from "./PeoplePicker.tsx";

export function OperationsWorkspace({ siteId, token = "" }: { siteId: string; token?: string }) {
  const [inventoryId, setInventoryId] = useState("");
  const [handoverId, setHandoverId] = useState("");
  const [result, setResult] = useState("");
  const [busy, setBusy] = useState(false);
  const [inventoryCode, setInventoryCode] = useState("");
  const [handoverCode, setHandoverCode] = useState("");
  const [assetPairs, setAssetPairs] = useState("");
  const [handoverItems, setHandoverItems] = useState("[]");
  const [recipientId, setRecipientId] = useState("00000000-0000-0000-0000-000000000002");
  const [selectedAssetIds, setSelectedAssetIds] = useState<string[]>([]);
  const [inventoryData, setInventoryData] = useState<Record<string, unknown> | null>(null);
  const [handoverData, setHandoverData] = useState<Record<string, unknown> | null>(null);
  async function load(kind: "inventory" | "handover") {
    setBusy(true); setResult("");
    try { const data = kind === "inventory" ? await getInventorySession(inventoryId, { siteId, token }) : await getHandover(handoverId, { siteId, token }); if (kind === "inventory") setInventoryData(data); else setHandoverData(data); setResult(`已載入：${String(data.code ?? data.id ?? "資料")}`); }
    catch (error) { setResult(error instanceof Error ? error.message : "載入失敗"); }
    finally { setBusy(false); }
  }
  async function inventoryAction(action: "start" | "review" | "complete" | "cancel") {
    if (!inventoryData) return; setBusy(true);
    try { const version = Number(inventoryData.row_version ?? 1); const fn = { start: startInventory, review: reviewInventory, complete: completeInventory, cancel: cancelInventory }[action]; const data = await fn(inventoryId, version, { siteId, token }); setInventoryData(data); setResult(`清點已${action === "start" ? "啟動" : action === "review" ? "進入覆核" : action === "complete" ? "完成" : "取消"}`); } catch (error) { setResult(error instanceof Error ? error.message : "清點操作失敗"); } finally { setBusy(false); }
  }
  async function handoverAction(action: "submit" | "accept" | "reject" | "cancel") {
    if (!handoverData) return; setBusy(true);
    try { const version = Number(handoverData.row_version ?? 1); const fn = { submit: submitHandover, accept: acceptHandover, reject: rejectHandover, cancel: cancelHandover }[action]; const data = action === "submit" ? await fn(handoverId, version, { siteId, token }, parseHandoverItems(handoverItems)) : await fn(handoverId, version, { siteId, token }); setHandoverData(data); setResult(`交接已${action === "submit" ? "提交" : action === "accept" ? "接受" : action === "reject" ? "拒絕" : "取消"}`); } catch (error) { setResult(error instanceof Error ? error.message : "交接操作失敗"); } finally { setBusy(false); }
  }
  async function createInventory(event: FormEvent) {
    event.preventDefault(); setBusy(true); setResult("");
    try {
      const id = crypto.randomUUID();
      const assets = parseAssetPairs(assetPairs);
      const data = await createInventorySession({ session_id: id, code: inventoryCode.trim(), scope_zone_ids: [...new Set(assets.map((pair) => pair[1]))], cutoff_at: new Date().toISOString(), created_at: new Date().toISOString(), active_assets: assets, empty_scope_confirmed: assets.length === 0 }, { siteId, token });
      setInventoryId(String(data.id ?? id)); setResult("清點草稿已建立");
    } catch (error) { setResult(error instanceof Error ? error.message : "建立清點失敗"); } finally { setBusy(false); }
  }
  async function createHandoverRecord(event: FormEvent) {
    event.preventDefault(); setBusy(true); setResult("");
    try {
      const id = crypto.randomUUID();
      parseHandoverItems(handoverItems);
      const data = await createHandover({ handover_id: id, code: handoverCode.trim(), from_user_id: "00000000-0000-0000-0000-000000000001", to_user_id: recipientId.trim(), shift_label: "未指定", created_at: new Date().toISOString() }, { siteId, token });
      setHandoverId(String(data.id ?? id)); setResult("交接草稿已建立");
    } catch (error) { setResult(error instanceof Error ? error.message : "建立交接失敗"); } finally { setBusy(false); }
  }
  return <section className="workspace" aria-label="清點與交接作業">
    <div className="editor"><div className="section-heading"><span>資產作業</span><strong>清點／交接</strong></div>
      <form onSubmit={createInventory}><label>建立清點代碼<input required minLength={1} value={inventoryCode} onChange={(event) => setInventoryCode(event.target.value)} /></label><AssetPicker options={{ siteId, token }} value={selectedAssetIds} onChange={setSelectedAssetIds} /><label>資產與區域（每行 asset_uuid,zone_uuid）<textarea value={assetPairs} onChange={(event) => setAssetPairs(event.target.value)} /></label><button type="submit" disabled={busy}>建立清點草稿</button></form>
      <label>清點編號<input value={inventoryId} onChange={(event) => setInventoryId(event.target.value)} placeholder="輸入清點 UUID" /></label>
      {inventoryId && <><button type="button" disabled={busy} onClick={() => load("inventory")}>查詢清點</button><InventoryExportPanel sessionId={inventoryId} siteId={siteId} /></>}
      {inventoryData && <div aria-label="清點狀態操作"><strong>狀態：{String(inventoryData.status ?? "未知")}</strong><div><button type="button" disabled={busy} onClick={() => inventoryAction("start")}>啟動</button><button type="button" disabled={busy} onClick={() => inventoryAction("review")}>進入覆核</button><button type="button" disabled={busy} onClick={() => inventoryAction("complete")}>完成</button><button type="button" disabled={busy} onClick={() => inventoryAction("cancel")}>取消</button></div></div>}
      <form onSubmit={createHandoverRecord}><label>建立交接代碼<input required minLength={1} value={handoverCode} onChange={(event) => setHandoverCode(event.target.value)} /></label><PeoplePicker options={{ siteId, token }} siteId={siteId} value={recipientId} onChange={setRecipientId} /><label>接收人 UUID<input required value={recipientId} onChange={(event) => setRecipientId(event.target.value)} /></label><label>交接項目 JSON<textarea value={handoverItems} onChange={(event) => setHandoverItems(event.target.value)} /></label><button type="submit" disabled={busy}>建立交接草稿</button></form>
      <label>交接編號<input value={handoverId} onChange={(event) => setHandoverId(event.target.value)} placeholder="輸入交接 UUID" /></label>
      {handoverId && <><button type="button" disabled={busy} onClick={() => load("handover")}>查詢交接</button><HandoverExportPanel handoverId={handoverId} siteId={siteId} /></>}
      {handoverData && <div aria-label="交接狀態操作"><strong>狀態：{String(handoverData.status ?? "未知")}</strong><div><button type="button" disabled={busy} onClick={() => handoverAction("submit")}>提交</button><button type="button" disabled={busy} onClick={() => handoverAction("accept")}>接受</button><button type="button" disabled={busy} onClick={() => handoverAction("reject")}>拒絕</button><button type="button" disabled={busy} onClick={() => handoverAction("cancel")}>取消</button></div></div>}
      {result && <p role="status">{result}</p>}
    </div>
    <aside className="flight-panel"><strong>安全提醒</strong><p>下載內容只會依目前登入者與站點權限提供，不能跨客戶讀取。</p></aside>
  </section>;
}
