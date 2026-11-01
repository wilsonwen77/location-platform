export type RoutePoint = { floor_id: string; x: number; y: number };
export type RouteSegment = { floor_id: string; points: [number, number][] };
export type RoutePreview = {
  status: "preview";
  method: string;
  accuracy_claim: string;
  segments: RouteSegment[];
  connector_ids: string[];
};

function record(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}

function point(value: unknown): value is [number, number] {
  return Array.isArray(value) && value.length === 2
    && typeof value[0] === "number" && Number.isFinite(value[0])
    && typeof value[1] === "number" && Number.isFinite(value[1]);
}

export function normalizeRoutePreview(value: unknown): RoutePreview {
  if (!record(value) || value.status !== "preview"
      || typeof value.method !== "string" || value.method.length === 0
      || typeof value.accuracy_claim !== "string" || value.accuracy_claim.length === 0
      || !Array.isArray(value.segments) || !Array.isArray(value.connector_ids)
      || !value.connector_ids.every((id) => typeof id === "string" && id.length > 0)) {
    throw new Error("NAVIGATION_ROUTE_CONTRACT_INVALID");
  }
  const segments = value.segments.map((raw) => {
    if (!record(raw) || typeof raw.floor_id !== "string" || raw.floor_id.length === 0
        || !Array.isArray(raw.points) || raw.points.length === 0 || !raw.points.every(point)) {
      throw new Error("NAVIGATION_ROUTE_CONTRACT_INVALID");
    }
    return { floor_id: raw.floor_id, points: raw.points };
  });
  return {
    status: "preview",
    method: value.method,
    accuracy_claim: value.accuracy_claim,
    segments,
    connector_ids: value.connector_ids,
  };
}

export function routeSummary(route: RoutePreview): string {
  const floors = route.segments.map((segment) => segment.floor_id).join(" → ");
  const connector = route.connector_ids.length > 0 ? `，經過 ${route.connector_ids.length} 個樓層連接點` : "";
  return `預覽路線：${floors}${connector}。${route.accuracy_claim}`;
}
