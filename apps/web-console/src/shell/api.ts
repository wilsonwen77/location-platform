import { normalizeCurrentUser, type CurrentUser } from "./model";

export class SessionApi {
  constructor(private token: string) {}

  async getCurrentUser(): Promise<CurrentUser> {
    const response = await fetch("/v1/me", {
      headers: {
        Accept: "application/json",
        Authorization: `Bearer ${this.token}`,
      },
    });
    const body: Record<string, unknown> = await response.json().catch(() => ({}));
    if (!response.ok) {
      const code = typeof body.code === "string" ? body.code : "AUTH_FAILED";
      const detail = typeof body.detail === "string" ? body.detail : "後端無法驗證這次登入情境。";
      const trace = typeof body.trace_id === "string" ? `（追蹤碼 ${body.trace_id}）` : "";
      throw new Error(`${code}：${detail}${trace}`);
    }
    return normalizeCurrentUser(body);
  }
}
