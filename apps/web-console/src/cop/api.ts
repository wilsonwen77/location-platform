import { normalizeLatestPositions, type LatestPositions } from "./model";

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
}
