import { normalizeRoutePreview, type RoutePreview, type RoutePoint } from "./model";

export async function requestRoute(siteId: string, start: RoutePoint | null, destination: RoutePoint,
  connectors: Record<string, unknown>[] = []): Promise<RoutePreview> {
  const response = await fetch(`/v1/navigation/route?site_id=${encodeURIComponent(siteId)}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ start, destination, connectors }),
  });
  const payload: unknown = await response.json();
  if (!response.ok) throw new Error(
    typeof payload === "object" && payload !== null && "code" in payload
      ? String((payload as { code: unknown }).code) : "NAVIGATION_REQUEST_FAILED");
  return normalizeRoutePreview(payload);
}
