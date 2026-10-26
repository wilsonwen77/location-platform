import {
  buildSafetyQuery,
  normalizeSafetyEventDetail,
  normalizeSafetyEventList,
  type SafetyEventDetail,
  type SafetyEventList,
  type SafetyFilters,
} from "./model";

export class SafetyApiProblem extends Error {
  constructor(public status: number, public code: string, message: string, public traceId?: string) {
    super(message);
  }
}

export class SafetyApi {
  constructor(private token: string) {}

  private async request(path: string): Promise<unknown> {
    const response = await fetch(path, {
      headers: { Accept: "application/json", Authorization: `Bearer ${this.token}` },
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new SafetyApiProblem(
        response.status,
        typeof body.code === "string" ? body.code : "SAFETY_REQUEST_FAILED",
        typeof body.detail === "string" ? body.detail : "安全事件服務目前無法完成這個動作。",
        typeof body.trace_id === "string" ? body.trace_id : undefined,
      );
    }
    return body;
  }

  async listEvents(filters: SafetyFilters): Promise<SafetyEventList> {
    const query = buildSafetyQuery(filters);
    return normalizeSafetyEventList(await this.request(`/v1/safety-events${query}`));
  }

  async getEvent(eventId: string): Promise<SafetyEventDetail> {
    return normalizeSafetyEventDetail(await this.request(`/v1/safety-events/${encodeURIComponent(eventId)}`));
  }
}
