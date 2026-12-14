export type ApiSession = { accessToken: string; organizationId: string };
export type ApiClient = { id: string; display_name: string; status: "active" | "archived"; created_at: string };
export type ApiOrganization = { id: string; name: string; role: "owner" | "admin" | "reviewer" | "preparer" | "viewer" };
export type ApiOrganizationMember = { user_id: string; role: ApiOrganization["role"]; label: string };
export type ApiExceptionAssignment = {
  id: string; assigned_user_id: string; assigned_by_user_id: string;
  status: "active" | "revoked"; assigned_at: string; revoked_at: string | null;
};
export type ApiAuditEvent = {
  id: string; actor_user_id: string; event_type: string; entity_type: string;
  entity_id: string; event_data: Record<string, unknown>; occurred_at: string;
};

export const FINANCE_SESSION_INVALID_EVENT = "finance-helper:session-invalid";

function notifySessionInvalid(): void {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(FINANCE_SESSION_INVALID_EVENT));
  }
}

async function requestIdentity<T>(accessToken: string, path: string): Promise<T> {
  const response = await fetch(path, {
    headers: { Authorization: `Bearer ${accessToken}` },
    cache: "no-store"
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401) notifySessionInvalid();
    const detail = typeof payload?.detail === "string" ? payload.detail : `Request failed (HTTP ${response.status}).`;
    throw new FinanceApiError(detail, response.status);
  }
  return payload as T;
}

export type ApiImport = {
  id: string;
  client_id: string;
  source_type: "gstr2b" | "purchase_register";
  status: "processing" | "completed" | "failed";
  valid_record_count: number;
  invalid_record_count: number;
  failure_code: string | null;
  validation_summary: { errors?: { row: number; message: string }[]; errors_truncated?: boolean };
  idempotent_replay: boolean;
  original_file_bytes_retained: false;
};
export type ApiRun = {
  id: string;
  client_id: string;
  rules_version: string;
  status: string;
  result_count: number;
  category_counts: Record<string, number>;
  exception_count: number;
  matches: {
    id: string;
    classification: string;
    difference_summary: {
      category: string;
      match_key: { supplier_gstin: string; document_type: string; invoice_number: string };
      differences: { field: string; gstr2b_value: string; purchase_value: string }[];
      explanation: string;
      gstr2b_source_rows: number[];
      purchase_source_rows: number[];
      gstr2b_source_record_ids: string[];
      purchase_source_record_ids: string[];
    };
  }[];
};

export class FinanceApiError extends Error {
  constructor(message: string, public readonly status: number) {
    super(message);
    this.name = "FinanceApiError";
  }
}

async function request<T>(session: ApiSession, path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${session.accessToken}`);
  headers.set("X-Organization-ID", session.organizationId);
  if (init.body && !(init.body instanceof Blob) && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(path, { ...init, headers, cache: "no-store" });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401) notifySessionInvalid();
    const detail = typeof payload?.detail === "string" ? payload.detail : `Request failed (HTTP ${response.status}).`;
    throw new FinanceApiError(detail, response.status);
  }
  return payload as T;
}

export const financeApi = {
  listOrganizations: (accessToken: string) =>
    requestIdentity<{ items: ApiOrganization[] }>(accessToken, "/api/v1/auth/organizations"),
  listOrganizationMembers: (accessToken: string, organizationId: string) =>
    requestIdentity<{ items: ApiOrganizationMember[] }>(
      accessToken, `/api/v1/auth/organizations/${encodeURIComponent(organizationId)}/members`
    ),
  listClients: (session: ApiSession, options: { limit?: number; offset?: number; search?: string; status?: "active" | "archived" } = {}) => {
    const query = new URLSearchParams();
    query.set("limit", String(options.limit ?? 25));
    query.set("offset", String(options.offset ?? 0));
    if (options.search?.trim()) query.set("search", options.search.trim());
    if (options.status) query.set("status", options.status);
    return request<{ items: ApiClient[]; total_count: number; limit: number; offset: number }>(
      session, `/api/v1/clients?${query.toString()}`
    );
  },
  createClient: (session: ApiSession, displayName: string) =>
    request<ApiClient>(session, "/api/v1/clients", {
      method: "POST", body: JSON.stringify({ display_name: displayName })
    }),
  archiveClient: (session: ApiSession, clientId: string) =>
    request<ApiClient>(session, `/api/v1/clients/${encodeURIComponent(clientId)}/archive`, {
      method: "POST"
    }),
  listImports: (session: ApiSession, clientId: string) =>
    request<{ items: ApiImport[] }>(session, `/api/v1/imports?client_id=${encodeURIComponent(clientId)}&limit=100`),
  createImport: (session: ApiSession, clientId: string, sourceType: "gstr2b" | "purchase_register", file: File, idempotencyKey: string) =>
    request<ApiImport>(session, `/api/v1/imports?client_id=${encodeURIComponent(clientId)}&source_type=${sourceType}`, {
      method: "POST",
      headers: { "Content-Type": "text/csv", "Idempotency-Key": idempotencyKey },
      body: file
    }),
  createRun: (session: ApiSession, payload: { client_id: string; gstr2b_import_job_id: string; purchase_register_import_job_id: string }, idempotencyKey: string) =>
    request<{ id: string; status: string; result_count: number; category_counts: Record<string, number>; rules_version: string }>(
      session, "/api/v1/reconciliation/runs", {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: JSON.stringify(payload)
      }
    ),
  getRun: (session: ApiSession, runId: string, offset = 0) =>
    request<ApiRun>(session, `/api/v1/reconciliation/runs/${encodeURIComponent(runId)}?limit=100&offset=${offset}`),
  listRuns: (session: ApiSession, clientId?: string, options: { limit?: number; offset?: number } = {}) => {
    const query = new URLSearchParams();
    if (clientId) query.set("client_id", clientId);
    query.set("limit", String(options.limit ?? 100));
    if (options.offset) query.set("offset", String(options.offset));
    return request<{ items: {
      id: string; client_id: string; rules_version: string; status: string;
      result_count: number; created_at: string; completed_at: string | null;
    }[]; total_count: number; limit: number; offset: number }>(session, `/api/v1/reconciliation/runs?${query.toString()}`);
  },
  listExceptions: (session: ApiSession, options: { clientId?: string; status?: string; search?: string; limit?: number; offset?: number } = {}) => {
    const query = new URLSearchParams();
    if (options.clientId) query.set("client_id", options.clientId);
    if (options.status) query.set("status", options.status);
    if (options.search?.trim()) query.set("search", options.search.trim());
    query.set("limit", String(options.limit ?? 50));
    query.set("offset", String(options.offset ?? 0));
    return request<{ items: {
      id: string; client_id: string; client_name: string; reconciliation_run_id: string;
      case_key: string; status: "open" | "in_review" | "resolved" | "dismissed";
      created_at: string; difference_summary: ApiRun["matches"][number]["difference_summary"] | null;
    }[]; total_count: number; limit: number; offset: number }>(session, `/api/v1/exceptions?${query.toString()}`);
  },
  listExceptionComments: (session: ApiSession, caseId: string) =>
    request<{ items: { id: string; author_user_id: string; body: string; created_at: string }[] }>(
      session, `/api/v1/exceptions/${encodeURIComponent(caseId)}/comments`
    ),
  addExceptionComment: (session: ApiSession, caseId: string, body: string) =>
    request<{ id: string; author_user_id: string; body: string; created_at: string }>(
      session, `/api/v1/exceptions/${encodeURIComponent(caseId)}/comments`,
      { method: "POST", body: JSON.stringify({ body }) }
    ),
  assignException: (session: ApiSession, caseId: string, assignedUserId: string) =>
    request<{ id: string; assigned_user_id: string; status: string; assigned_at: string }>(
      session, `/api/v1/exceptions/${encodeURIComponent(caseId)}/assign`,
      { method: "POST", body: JSON.stringify({ assigned_user_id: assignedUserId }) }
    ),
  listExceptionAssignments: (session: ApiSession, caseId: string, options: { limit?: number; offset?: number } = {}) => {
    const query = new URLSearchParams();
    query.set("limit", String(options.limit ?? 50));
    query.set("offset", String(options.offset ?? 0));
    return request<{ items: ApiExceptionAssignment[]; total_count: number; limit: number; offset: number }>(
      session, `/api/v1/exceptions/${encodeURIComponent(caseId)}/assignments?${query.toString()}`
    );
  },
  revokeExceptionAssignment: (session: ApiSession, caseId: string, assignmentId: string) =>
    request<ApiExceptionAssignment>(
      session, `/api/v1/exceptions/${encodeURIComponent(caseId)}/assignments/${encodeURIComponent(assignmentId)}/revoke`,
      { method: "POST" }
    ),
  updateExceptionStatus: (session: ApiSession, caseId: string, status: "open" | "in_review" | "resolved" | "dismissed") =>
    request<{ id: string; status: "open" | "in_review" | "resolved" | "dismissed" }>(
      session, `/api/v1/exceptions/${encodeURIComponent(caseId)}/status`,
      { method: "PATCH", body: JSON.stringify({ status }) }
    ),
  listAuditEvents: (session: ApiSession, options: { entityType?: string; eventType?: string; limit?: number; offset?: number } = {}) => {
    const query = new URLSearchParams();
    if (options.entityType) query.set("entity_type", options.entityType);
    if (options.eventType) query.set("event_type", options.eventType);
    query.set("limit", String(options.limit ?? 30));
    query.set("offset", String(options.offset ?? 0));
    return request<{ items: {
      id: string; actor_user_id: string; event_type: string; entity_type: string;
      entity_id: string; event_data: Record<string, unknown>; occurred_at: string;
    }[]; limit: number; offset: number }>(session, `/api/v1/audit-events?${query.toString()}`);
  }
};
