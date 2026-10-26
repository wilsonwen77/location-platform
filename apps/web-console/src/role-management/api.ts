import type { DraftRequest, RoleImpact, RoleRevision, RoleTemplate } from "./model";

export type RoleAssignment = {
  id: string;
  principal_id: string;
  role_id: string;
  site_id?: string;
  status: "active" | "revoked";
  valid_from: string;
  valid_until?: string;
};

export class ApiProblem extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public traceId?: string,
  ) {
    super(message);
  }
}

export class RoleApi {
  constructor(private baseUrl: string, private token: string) {}

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const response = await fetch(`${this.baseUrl.replace(/\/$/, "")}${path}`, {
      ...init,
      headers: {
        Accept: "application/json",
        Authorization: `Bearer ${this.token}`,
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        ...init.headers,
      },
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new ApiProblem(response.status, body.code ?? "REQUEST_FAILED",
        body.detail ?? "伺服器無法完成這個動作。", body.trace_id);
    }
    return body as T;
  }

  async listTemplates(siteId?: string): Promise<RoleTemplate[]> {
    const query = siteId ? `?site_id=${encodeURIComponent(siteId)}` : "";
    return (await this.request<{ items: RoleTemplate[] }>(`/v1/admin/role-templates${query}`)).items;
  }

  createRevision(payload: DraftRequest, idempotencyKey: string) {
    return this.request<RoleRevision>("/v1/admin/tenant-roles", {
      method: "POST", headers: { "Idempotency-Key": idempotencyKey }, body: JSON.stringify(payload),
    });
  }

  previewRevision(id: string) {
    return this.request<RoleImpact>(`/v1/admin/tenant-roles/${id}:preview`, { method: "POST" });
  }

  approveRevision(id: string, contentHash: string, reason: string) {
    return this.request<RoleRevision>(`/v1/admin/tenant-roles/${id}:approve`, {
      method: "POST", body: JSON.stringify({ decision: "approve", content_hash: contentHash, reason }),
    });
  }

  activateRevision(id: string, rowVersion: number) {
    return this.request<RoleRevision>(`/v1/admin/tenant-roles/${id}:activate`, {
      method: "POST", headers: { "If-Match": `"${rowVersion}"` },
    });
  }

  assignRole(payload: Record<string, string>, idempotencyKey: string) {
    return this.request<RoleAssignment>("/v1/admin/role-assignments", {
      method: "POST", headers: { "Idempotency-Key": idempotencyKey }, body: JSON.stringify(payload),
    });
  }

  revokeAssignment(id: string, reason: string) {
    return this.request<RoleAssignment>(`/v1/admin/role-assignments/${id}:revoke`, {
      method: "POST", body: JSON.stringify({ reason }),
    });
  }
}
