import { describe, expect, it, vi, afterEach } from "vitest";
import { financeApi, FinanceApiError, FINANCE_SESSION_INVALID_EVENT } from "../../src/api/financeApi";

function response(payload: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload
  };
}

const session = {
  accessToken: "synthetic-access-token",
  organizationId: "a1000000-0000-4000-8000-000000000001"
};

afterEach(() => vi.unstubAllGlobals());

describe("authenticated Finance Helper API client", () => {
  it("loads verified organizations and owner/admin member identifiers without a client-selected tenant header", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(response({ items: [{ id: session.organizationId, name: "Synthetic Firm", role: "owner" }] }))
      .mockResolvedValueOnce(response({ items: [{ user_id: "a2000000-0000-4000-8000-000000000002", role: "reviewer", label: "Reviewer · 000002" }] }));
    vi.stubGlobal("fetch", fetchMock);

    const organizations = await financeApi.listOrganizations("synthetic-access-token");
    const members = await financeApi.listOrganizationMembers("synthetic-access-token", session.organizationId);

    expect(organizations.items[0]).toMatchObject({ id: session.organizationId, name: "Synthetic Firm", role: "owner" });
    expect(members.items[0]).toMatchObject({ role: "reviewer", label: "Reviewer · 000002" });
    const [orgUrl, orgInit] = fetchMock.mock.calls[0];
    const [memberUrl, memberInit] = fetchMock.mock.calls[1];
    expect(orgUrl).toBe("/api/v1/auth/organizations");
    expect(memberUrl).toBe(`/api/v1/auth/organizations/${session.organizationId}/members`);
    for (const init of [orgInit, memberInit]) {
      const headers = new Headers((init as RequestInit).headers);
      expect(headers.get("Authorization")).toBe("Bearer synthetic-access-token");
      expect(headers.has("X-Organization-ID")).toBe(false);
      expect((init as RequestInit).cache).toBe("no-store");
    }
  });

  it("attaches bearer and organization headers to tenant-scoped reads", async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => response({ items: [] }));
    vi.stubGlobal("fetch", fetchMock);

    await financeApi.listClients(session);

    const [url, init] = fetchMock.mock.calls[0];
    const headers = new Headers((init as RequestInit).headers);
    expect(url).toBe("/api/v1/clients?limit=25&offset=0");
    expect(headers.get("Authorization")).toBe("Bearer synthetic-access-token");
    expect(headers.get("X-Organization-ID")).toBe(session.organizationId);
    expect((init as RequestInit).cache).toBe("no-store");
  });

  it("supports searchable, filtered, paginated client reads and tenant-scoped writes", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(response({ items: [], total_count: 0, limit: 25, offset: 25 }))
      .mockResolvedValueOnce(response({ id: "c3000000-0000-4000-8000-000000000003", display_name: "Synthetic Client", status: "active", created_at: "2026-12-10T08:00:00Z" }, 201))
      .mockResolvedValueOnce(response({ id: "c3000000-0000-4000-8000-000000000003", display_name: "Synthetic Client", status: "archived", created_at: "2026-12-10T08:00:00Z" }));
    vi.stubGlobal("fetch", fetchMock);

    const listed = await financeApi.listClients(session, { limit: 25, offset: 25, search: "Synthetic", status: "active" });
    await financeApi.createClient(session, "Synthetic Client");
    await financeApi.archiveClient(session, "c3000000-0000-4000-8000-000000000003");

    expect(listed.total_count).toBe(0);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/clients?limit=25&offset=25&search=Synthetic&status=active");
    expect(fetchMock.mock.calls[1][0]).toBe("/api/v1/clients");
    expect(fetchMock.mock.calls[2][0]).toBe("/api/v1/clients/c3000000-0000-4000-8000-000000000003/archive");
    expect(JSON.parse(String(fetchMock.mock.calls[1][1]?.body))).toEqual({ display_name: "Synthetic Client" });
    for (const [, init] of fetchMock.mock.calls) {
      const headers = new Headers((init as RequestInit).headers);
      expect(headers.get("Authorization")).toBe("Bearer synthetic-access-token");
      expect(headers.get("X-Organization-ID")).toBe(session.organizationId);
    }
  });

  it("loads organization-wide reconciliation runs and paginated audit history", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(response({ items: [] }))
      .mockResolvedValueOnce(response({ items: [] }))
      .mockResolvedValueOnce(response({ items: [] }));
    vi.stubGlobal("fetch", fetchMock);

    await financeApi.listRuns(session);
    await financeApi.listAuditEvents(session, { entityType: "reconciliation_run", limit: 50, offset: 0 });
    await financeApi.listAuditEvents(session, { eventType: "reconciliation.completed", limit: 25, offset: 25 });

    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/reconciliation/runs?limit=100");
    expect(fetchMock.mock.calls[1][0]).toBe("/api/v1/audit-events?entity_type=reconciliation_run&limit=50&offset=0");
    expect(fetchMock.mock.calls[2][0]).toBe("/api/v1/audit-events?event_type=reconciliation.completed&limit=25&offset=25");
    for (const [, init] of fetchMock.mock.calls) {
      const headers = new Headers((init as RequestInit).headers);
      expect(headers.get("Authorization")).toBe("Bearer synthetic-access-token");
      expect(headers.get("X-Organization-ID")).toBe(session.organizationId);
      expect((init as RequestInit).cache).toBe("no-store");
    }
  });

  it("supports offset-paginated run and exception history with organization totals", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(response({ items: [], total_count: 245, limit: 100, offset: 100 }))
      .mockResolvedValueOnce(response({ items: [], total_count: 345, limit: 100, offset: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    const runs = await financeApi.listRuns(session, undefined, { limit: 100, offset: 100 });
    const cases = await financeApi.listExceptions(session, { status: "open", limit: 100, offset: 200 });

    expect(runs.total_count).toBe(245);
    expect(cases.total_count).toBe(345);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/reconciliation/runs?limit=100&offset=100");
    expect(fetchMock.mock.calls[1][0]).toBe("/api/v1/exceptions?status=open&limit=100&offset=200");
  });

  it("uploads CSV bytes with a stable idempotency key and no JSON content type", async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => response({
      id: "c1000000-0000-4000-8000-000000000001",
      status: "completed",
      original_file_bytes_retained: false
    }));
    vi.stubGlobal("fetch", fetchMock);
    const file = new File(["synthetic,csv"], "sample.csv", { type: "text/csv" });

    await financeApi.createImport(session, "c2000000-0000-4000-8000-000000000001", "gstr2b", file, "fh-test-idempotency");

    const [url, init] = fetchMock.mock.calls[0];
    const headers = new Headers((init as RequestInit).headers);
    expect(url).toContain("/api/v1/imports?client_id=");
    expect(headers.get("Content-Type")).toBe("text/csv");
    expect(headers.get("Idempotency-Key")).toBe("fh-test-idempotency");
    expect(init?.body).toBe(file);
  });

  it("signals session invalidation on HTTP 401 but not on permission-denied HTTP 403", async () => {
    const listener = vi.fn();
    window.addEventListener(FINANCE_SESSION_INVALID_EVENT, listener);
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(response({ detail: "Authentication is no longer valid." }, 401))
      .mockResolvedValueOnce(response({ detail: "Organization access is not authorized." }, 403));
    vi.stubGlobal("fetch", fetchMock);

    await expect(financeApi.listClients(session)).rejects.toMatchObject({ status: 401 });
    expect(listener).toHaveBeenCalledTimes(1);

    await expect(financeApi.listClients(session)).rejects.toMatchObject({ status: 403 });
    expect(listener).toHaveBeenCalledTimes(1);
    window.removeEventListener(FINANCE_SESSION_INVALID_EVENT, listener);
  });

  it("signals invalidation for identity-scoped requests too", async () => {
    const listener = vi.fn();
    window.addEventListener(FINANCE_SESSION_INVALID_EVENT, listener);
    vi.stubGlobal("fetch", vi.fn(async () => response({ detail: "Authentication is no longer valid." }, 401)));

    await expect(financeApi.listOrganizations("synthetic-access-token")).rejects.toMatchObject({ status: 401 });
    expect(listener).toHaveBeenCalledTimes(1);
    window.removeEventListener(FINANCE_SESSION_INVALID_EVENT, listener);
  });

  it("surfaces authorization failures without swallowing HTTP status", async () => {
    vi.stubGlobal("fetch", vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => response({ detail: "Organization access is not authorized." }, 403)));

    await expect(financeApi.listClients(session)).rejects.toMatchObject({
      name: "FinanceApiError",
      status: 403,
      message: "Organization access is not authorized."
    });
    expect(() => new FinanceApiError("denied", 403)).not.toThrow();
  });

  it("loads tenant-scoped assignment history and revokes a specific assignment", async () => {
    const assignment = {
      id: "a9000000-0000-4000-8000-000000000001",
      assigned_user_id: "a8000000-0000-4000-8000-000000000001",
      assigned_by_user_id: "a7000000-0000-4000-8000-000000000001",
      status: "revoked",
      assigned_at: "2026-12-10T08:00:00Z",
      revoked_at: "2026-12-10T08:05:00Z"
    };
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(response({ items: [assignment], total_count: 1, limit: 50, offset: 0 }))
      .mockResolvedValueOnce(response(assignment));
    vi.stubGlobal("fetch", fetchMock);

    const history = await financeApi.listExceptionAssignments(session, "a2000000-0000-4000-8000-000000000001");
    const revoked = await financeApi.revokeExceptionAssignment(
      session,
      "a2000000-0000-4000-8000-000000000001",
      assignment.id
    );

    expect(history.total_count).toBe(1);
    expect(history.items[0].status).toBe("revoked");
    expect(revoked.revoked_at).toBe(assignment.revoked_at);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/exceptions/a2000000-0000-4000-8000-000000000001/assignments?limit=50&offset=0");
    expect(fetchMock.mock.calls[1][0]).toBe("/api/v1/exceptions/a2000000-0000-4000-8000-000000000001/assignments/a9000000-0000-4000-8000-000000000001/revoke");
    expect(fetchMock.mock.calls[1][1]?.method).toBe("POST");
    for (const [, init] of fetchMock.mock.calls) {
      const headers = new Headers((init as RequestInit).headers);
      expect(headers.get("Authorization")).toBe("Bearer synthetic-access-token");
      expect(headers.get("X-Organization-ID")).toBe(session.organizationId);
      expect((init as RequestInit).cache).toBe("no-store");
    }
  });

});