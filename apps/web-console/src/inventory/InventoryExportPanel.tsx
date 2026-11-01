import { CsvDownloadButton } from "../shared/CsvDownloadButton.tsx";
import { inventoryExportUrl } from "./api.ts";
export function InventoryExportPanel({ sessionId, siteId }: { sessionId: string; siteId: string }) {
  return <section aria-label="清點匯出"><h3>清點結果</h3><CsvDownloadButton href={inventoryExportUrl(sessionId, siteId)} label="下載清點 CSV" /></section>;
}
