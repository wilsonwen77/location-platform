// 民防疏散 demo API 客戶端。固定同源路徑（避免 Token 外送）；Bearer 認證（身分非帳號）。
// 端點 /v1/civildef/evac-plan 旗標 off 時後端不註冊→404；此處把 404 轉為清楚訊息。
import type { EvacPlan } from "./model";

export class CivilDefApiProblem extends Error {
  status: number;
  code: string;
  traceId?: string;
  constructor(status: number, code: string, message: string, traceId?: string) {
    super(message);
    this.name = "CivilDefApiProblem";
    this.status = status;
    this.code = code;
    this.traceId = traceId;
  }
}

export interface EvacPlanRequest {
  impact?: { lat: number; lng: number; radius_km: number } | null;
  shelter_limit?: number;
  cells?: number;
  supply_budget?: number;
}

export class CivilDefApi {
  private token: string;
  constructor(token: string) {
    this.token = token;
  }

  async evacPlan(body: EvacPlanRequest): Promise<EvacPlan> {
    let res: Response;
    try {
      res = await fetch("/v1/civildef/evac-plan", {
        method: "POST",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/json",
          Authorization: `Bearer ${this.token}`,
        },
        body: JSON.stringify(body ?? {}),
      });
    } catch (err) {
      throw new CivilDefApiProblem(0, "NETWORK", "無法連線到後端（dev server 是否啟動？）");
    }
    if (res.status === 404) {
      throw new CivilDefApiProblem(
        404, "DEMO_DISABLED",
        "民防 demo 端點未啟用：後端需設環境變數 LOC_ENABLE_CIVILDEF_DEMO=1（demo 專用，正式預設關閉）。",
      );
    }
    let data: unknown = null;
    try {
      data = await res.json();
    } catch {
      /* 非 JSON 回應；下方以狀態碼處理 */
    }
    if (!res.ok) {
      const d = (data ?? {}) as { code?: string; detail?: string; title?: string; trace_id?: string };
      throw new CivilDefApiProblem(
        res.status, d.code ?? "ERROR",
        d.detail ?? d.title ?? `請求失敗（${res.status}）`, d.trace_id,
      );
    }
    return data as EvacPlan;
  }
}
