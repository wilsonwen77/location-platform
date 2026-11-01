import { serializeCsv, type CsvRow } from "../shared/csv.ts";

export type InventoryStatus = "draft" | "running" | "review" | "completed" | "cancelled";
export interface InventorySessionView { id: string; code: string; status: InventoryStatus; row_version: number; cutoff_at: string; items: Array<Record<string, unknown>>; }
export const inventoryStatusLabel: Record<InventoryStatus, string> = {
  draft: "草稿", running: "清點中", review: "待覆核", completed: "已完成", cancelled: "已取消",
};
export function inventoryCsvRows(session: InventorySessionView): CsvRow[] {
  return session.items.map((item) => ({ session_id: session.id, code: session.code, status: inventoryStatusLabel[session.status],
    asset_id: String(item.asset_id ?? ""), result: String(item.result ?? ""), expected_zone_id: String(item.expected_zone_id ?? ""),
    observed_zone_id: String(item.observed_zone_id ?? ""), note: String(item.note ?? "") }));
}
export function exportInventoryCsv(session: InventorySessionView): string {
  return serializeCsv(inventoryCsvRows(session), ["session_id", "code", "status", "asset_id", "result", "expected_zone_id", "observed_zone_id", "note"]);
}
export function inventoryOperationHeaders(rowVersion: number): HeadersInit { return { "Content-Type": "application/json", "If-Match": String(rowVersion) }; }
