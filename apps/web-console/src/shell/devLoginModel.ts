export type DevLoginProbeKind = "disabled" | "ready" | "error";

/**
 * 後端只有在 dev-login 旗標關閉時，才會用 JSON 404 回覆。
 * HTML 404 通常是 Vite/代理沒有接到 API，必須顯示連線錯誤，不能靜默隱藏。
 */
export function classifyDevLoginProbe(status: number, contentType: string): DevLoginProbeKind {
  const isJson = contentType.toLowerCase().includes("application/json");
  if (status === 404 && isJson) return "disabled";
  if (status < 200 || status >= 300 || !isJson) return "error";
  return "ready";
}

export function shouldRenderDevLoginPanel(kind: DevLoginProbeKind | "idle" | "loading"): boolean {
  return kind !== "disabled";
}
