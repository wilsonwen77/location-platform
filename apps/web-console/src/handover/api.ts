import { csvDownloadUrl, operationRequest } from "../shared/download.ts";
export const handoverExportUrl = (id: string, siteId: string) => csvDownloadUrl(`/v1/handovers/${encodeURIComponent(id)}/export.csv`, siteId);
export const handoverRejectRequest = (version: number, reason: string, rejectedAt: string) => operationRequest("/reject", version, { reason, rejected_at: rejectedAt, expected_version: version });
