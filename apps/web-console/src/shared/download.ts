export function csvDownloadUrl(path: string, siteId: string): string {
  const join = path.includes("?") ? "&" : "?";
  return `${path}${join}site_id=${encodeURIComponent(siteId)}`;
}

export function operationRequest(path: string, rowVersion: number, body: Record<string, unknown> = {}): RequestInit {
  return { method: "POST", headers: { "Content-Type": "application/json", "If-Match": String(rowVersion) }, body: JSON.stringify(body) };
}
