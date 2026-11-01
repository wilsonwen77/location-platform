import { normalizeLatestPositions, parseIndoorFloorGeometry, type IndoorFloorGeometry, type LatestPositions } from "./model";

export class CopApiProblem extends Error {
  constructor(public status: number, public code: string, message: string, public traceId?: string) {
    super(message);
  }
}

// 態勢感知作戰圖 API：讀既有契約 GET /v1/positions/latest（規格 03）。相對路徑＋Bearer，與其他模組一致。
export class CopApi {
  constructor(private token: string) {}

  private async request(path: string): Promise<unknown> {
    const response = await fetch(path, {
      headers: { Accept: "application/json", Authorization: `Bearer ${this.token}` },
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      const b = body as Record<string, unknown>;
      throw new CopApiProblem(
        response.status,
        typeof b.code === "string" ? b.code : "COP_REQUEST_FAILED",
        typeof b.detail === "string" ? b.detail : "作戰圖服務目前無法取得位置。",
        typeof b.trace_id === "string" ? b.trace_id : undefined,
      );
    }
    return body;
  }

  async latestPositions(siteId: string): Promise<LatestPositions> {
    const query = `?site_id=${encodeURIComponent(siteId)}`;
    return normalizeLatestPositions(await this.request(`/v1/positions/latest${query}`));
  }

  async floorGeometry(siteId: string, floorId: string): Promise<IndoorFloorGeometry> {
    const query = `?site_id=${encodeURIComponent(siteId)}&floor_id=${encodeURIComponent(floorId)}`;
    const body = await this.request(`/v1/floors/geometry${query}`) as { items?: unknown[] };
    const item = Array.isArray(body.items) ? body.items[0] : null;
    if (!item) throw new CopApiProblem(404, "FLOOR_GEOMETRY_NOT_FOUND", "找不到這個樓層的平面資料。");
    return parseIndoorFloorGeometry(item);
  }
}
