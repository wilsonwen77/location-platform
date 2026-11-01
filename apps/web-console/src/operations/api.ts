export type OperationApiOptions = { token: string; siteId: string };
async function request<T>(path: string, options: OperationApiOptions, init?: RequestInit): Promise<T> {
  const response = await fetch(`${path}${path.includes("?") ? "&" : "?"}site_id=${encodeURIComponent(options.siteId)}`, {
    ...init, headers: { Authorization: `Bearer ${options.token}`, "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!response.ok) throw new Error(`操作請求失敗（HTTP ${response.status}）`);
  return await response.json() as T;
}
export function getInventorySession(id: string, options: OperationApiOptions) { return request<Record<string, unknown>>(`/v1/inventory/sessions/${encodeURIComponent(id)}`, options); }
export function getHandover(id: string, options: OperationApiOptions) { return request<Record<string, unknown>>(`/v1/handovers/${encodeURIComponent(id)}`, options); }
export function createInventorySession(body: Record<string, unknown>, options: OperationApiOptions) { return request<Record<string, unknown>>("/v1/inventory/sessions", options, { method: "POST", body: JSON.stringify(body) }); }
export function createHandover(body: Record<string, unknown>, options: OperationApiOptions) { return request<Record<string, unknown>>("/v1/handovers", options, { method: "POST", body: JSON.stringify(body) }); }
