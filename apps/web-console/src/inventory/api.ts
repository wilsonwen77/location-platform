import { csvDownloadUrl, operationRequest } from "../shared/download.ts";
export const inventoryExportUrl = (id: string, siteId: string) => csvDownloadUrl(`/v1/inventory/sessions/${encodeURIComponent(id)}/export.csv`, siteId);
export const inventoryStartRequest = (version: number, at: string) => operationRequest("/start", version, { at });
export const inventoryCancelRequest = (version: number) => operationRequest("/cancel", version);
