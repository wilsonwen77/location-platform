import { serializeCsv, type CsvRow } from "../shared/csv.ts";

export type HandoverStatus = "draft" | "submitted" | "accepted" | "rejected" | "cancelled";
export interface HandoverView { id: string; code: string; status: HandoverStatus; row_version: number; items: Array<Record<string, unknown>>; }
export const handoverStatusLabel: Record<HandoverStatus, string> = {
  draft: "草稿", submitted: "待接收", accepted: "已接收", rejected: "已拒絕", cancelled: "已取消",
};
export function handoverCsvRows(handover: HandoverView): CsvRow[] {
  return handover.items.map((item) => ({ handover_id: handover.id, code: handover.code, status: handoverStatusLabel[handover.status],
    asset_id: String(item.asset_id ?? ""), condition_from: String(item.condition_from ?? ""), condition_to: String(item.condition_to ?? ""),
    discrepancy_note: String(item.discrepancy_note ?? "") }));
}
export function exportHandoverCsv(handover: HandoverView): string {
  return serializeCsv(handoverCsvRows(handover), ["handover_id", "code", "status", "asset_id", "condition_from", "condition_to", "discrepancy_note"]);
}
export function handoverOperationHeaders(rowVersion: number): HeadersInit { return { "Content-Type": "application/json", "If-Match": String(rowVersion) }; }
