import { CsvDownloadButton } from "../shared/CsvDownloadButton.tsx";
import { handoverExportUrl } from "./api.ts";
export function HandoverExportPanel({ handoverId, siteId }: { handoverId: string; siteId: string }) {
  return <section aria-label="交接匯出"><h3>交接結果</h3><CsvDownloadButton href={handoverExportUrl(handoverId, siteId)} label="下載交接 CSV" /></section>;
}
