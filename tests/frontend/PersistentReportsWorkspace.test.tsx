import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { PersistentReportsWorkspace } from "../../src/components/PersistentReportsWorkspace";
import { financeApi } from "../../src/api/financeApi";
import { downloadCsvFile } from "../../src/utils/downloadCsv";

vi.mock("../../src/utils/downloadCsv", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../src/utils/downloadCsv")>()),
  downloadCsvFile: vi.fn()
}));

const session = {
  accessToken: "synthetic-reports-token",
  organizationId: "a1000000-0000-4000-8000-000000000001"
};
const run = {
  id: "b3000000-0000-4000-8000-000000000001",
  client_id: "a3000000-0000-4000-8000-000000000001",
  rules_version: "rules-v0.1",
  status: "completed",
  result_count: 1,
  created_at: "2026-12-10T08:00:00Z",
  completed_at: "2026-12-10T08:01:00Z"
};
const detail = {
  ...run,
  category_counts: { exact: 1 },
  exception_count: 0,
  matches: [{
    id: "b4000000-0000-4000-8000-000000000001",
    classification: "exact",
    difference_summary: {
      match_key: { supplier_gstin: "18AABCA1234F1Z5", document_type: "invoice", invoice_number: "SYN-001" },
      differences: [],
      explanation: "Synthetic exact match.",
      gstr2b_source_rows: [2],
      purchase_source_rows: [2],
      gstr2b_source_record_ids: ["b5000000-0000-4000-8000-000000000001"],
      purchase_source_record_ids: ["b6000000-0000-4000-8000-000000000001"]
    }
  }]
};
function response(payload: unknown, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => payload };
}

describe("persistent reports and audit workspace", () => {
  afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

  it("loads saved run details, client names and audit events", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.startsWith("/api/v1/clients?")) return response({ items: [{
        id: run.client_id, display_name: "Synthetic Co", status: "active", created_at: run.created_at
      }], total_count: 1, limit: 100, offset: 0 });
      if (url === "/api/v1/reconciliation/runs?limit=100") return response({ items: [run], limit: 100, offset: 0 });
      if (url === "/api/v1/audit-events?limit=50&offset=0") return response({ items: [{
        id: "b7000000-0000-4000-8000-000000000001",
        actor_user_id: "b8000000-0000-4000-8000-000000000001",
        event_type: "reconciliation.completed",
        entity_type: "reconciliation_run",
        entity_id: run.id,
        event_data: {},
        occurred_at: run.completed_at
      }], limit: 50, offset: 0 });
      if (url === `/api/v1/reconciliation/runs/${run.id}?limit=100&offset=0`) return response(detail);
      return response({ detail: "Unexpected request" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<PersistentReportsWorkspace session={session}/>);
    expect(await screen.findByRole("heading", { name: "Synthetic Co" })).toBeInTheDocument();
    expect(await screen.findByText("SYN-001")).toBeInTheDocument();
    expect(screen.getByText("reconciliation · completed")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Export CSV" })).toBeEnabled();
    for (const call of fetchMock.mock.calls) {
      const headers = new Headers((call[1] as RequestInit | undefined)?.headers);
      expect(headers.get("Authorization")).toBe("Bearer synthetic-reports-token");
      expect(headers.get("X-Organization-ID")).toBe(session.organizationId);
    }
  });

  it("loads older saved reports incrementally and opens their detail", async () => {
    const firstPage = Array.from({ length: 100 }, (_, index) => ({
      ...run,
      id: `b3000000-0000-4000-8000-${String(index + 1).padStart(12, "0")}`,
      created_at: "2026-12-10T08:00:00Z"
    }));
    const olderRun = {
      ...run,
      id: "b3000000-0000-4000-8000-000000000999",
      client_id: "a3000000-0000-4000-8000-000000000099",
      created_at: "2026-10-10T08:00:00Z"
    };
    const olderDetail = {
      ...detail,
      ...olderRun,
      matches: [{
        ...detail.matches[0],
        id: "b4000000-0000-4000-8000-000000000999",
        difference_summary: {
          ...detail.matches[0].difference_summary,
          match_key: { ...detail.matches[0].difference_summary.match_key, invoice_number: "OLDER-SAVED-INVOICE" }
        }
      }]
    };
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.startsWith("/api/v1/clients?")) return response({ items: [
        { id: run.client_id, display_name: "Synthetic Co", status: "active", created_at: run.created_at },
        { id: olderRun.client_id, display_name: "October Archive Client", status: "active", created_at: olderRun.created_at }
      ], total_count: 2, limit: 100, offset: 0 });
      if (url === "/api/v1/reconciliation/runs?limit=100") return response({ items: firstPage, total_count: 101, limit: 100, offset: 0 });
      if (url === "/api/v1/reconciliation/runs?limit=100&offset=100") return response({ items: [olderRun], total_count: 101, limit: 100, offset: 100 });
      if (url === "/api/v1/audit-events?limit=50&offset=0") return response({ items: [] });
      if (url === `/api/v1/reconciliation/runs/${firstPage[0].id}?limit=100&offset=0`) return response(detail);
      if (url === `/api/v1/reconciliation/runs/${olderRun.id}?limit=100&offset=0`) return response(olderDetail);
      return response({ detail: "Unexpected request" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<PersistentReportsWorkspace session={session}/>);
    expect(await screen.findByText("SYN-001")).toBeInTheDocument();
    const loadOlder = await screen.findByRole("button", { name: /Load older runs/ });
    fireEvent.click(loadOlder);
    const olderRow = await screen.findByRole("button", { name: /October Archive Client/ });
    fireEvent.click(olderRow);
    expect(await screen.findByText("OLDER-SAVED-INVOICE")).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([url]) => String(url) === "/api/v1/reconciliation/runs?limit=100&offset=100")).toBe(true);
  });

  it("keeps saved reports available when audit permission is denied", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.startsWith("/api/v1/clients?")) return response({ items: [{
        id: run.client_id, display_name: "Synthetic Co", status: "active", created_at: run.created_at
      }], total_count: 1, limit: 100, offset: 0 });
      if (url === "/api/v1/reconciliation/runs?limit=100") return response({ items: [run], limit: 100, offset: 0 });
      if (url.startsWith("/api/v1/audit-events?")) return response({ detail: "Audit access is not available for this role." }, 403);
      if (url.startsWith(`/api/v1/reconciliation/runs/${run.id}?`)) return response(detail);
      return response({ detail: "Unexpected request" }, 404);
    }));
    render(<PersistentReportsWorkspace session={session}/>);
    expect(await screen.findByText("SYN-001")).toBeInTheDocument();
    expect(await screen.findByRole("alert")).toHaveTextContent("Audit access is not available for this role.");
  });
  it("does not let an old tenant report detail overwrite the newly selected organization", async () => {
    const oldRun = { ...run, id: "b3000000-0000-4000-8000-000000000011" };
    const newRun = { ...run, id: "b3000000-0000-4000-8000-000000000022" };
    const oldDetail = { ...detail, id: oldRun.id, matches: [{ ...detail.matches[0], id: "b4000000-0000-4000-8000-000000000011", difference_summary: { ...detail.matches[0].difference_summary, match_key: { ...detail.matches[0].difference_summary.match_key, invoice_number: "OLD-TENANT-INVOICE" } } }] };
    const newDetail = { ...detail, id: newRun.id, matches: [{ ...detail.matches[0], id: "b4000000-0000-4000-8000-000000000022", difference_summary: { ...detail.matches[0].difference_summary, match_key: { ...detail.matches[0].difference_summary.match_key, invoice_number: "NEW-TENANT-INVOICE" } } }] };
    let resolveOldDetail: ((value: typeof oldDetail) => void) | undefined;

    vi.spyOn(financeApi, "listClients").mockImplementation(async current => ({
      items: [{ id: current.organizationId === session.organizationId ? oldRun.client_id : "a9000000-0000-4000-8000-000000000009", display_name: "Synthetic Co", status: "active", created_at: run.created_at }],
      total_count: 1, limit: 100, offset: 0
    }));
    vi.spyOn(financeApi, "listRuns").mockImplementation(async current => ({
      items: [current.organizationId === session.organizationId ? oldRun : newRun]
    }));
    vi.spyOn(financeApi, "listAuditEvents").mockResolvedValue({ items: [] });
    vi.spyOn(financeApi, "getRun").mockImplementation(async current => {
      if (current.organizationId === session.organizationId) {
        return await new Promise(resolve => { resolveOldDetail = resolve; });
      }
      return newDetail;
    });

    const { rerender } = render(<PersistentReportsWorkspace session={session}/>);
    await waitFor(() => expect(resolveOldDetail).toBeDefined());

    rerender(<PersistentReportsWorkspace session={{ ...session, organizationId: "b1000000-0000-4000-8000-000000000001" }}/>);
    expect(await screen.findByText("NEW-TENANT-INVOICE")).toBeInTheDocument();

    resolveOldDetail?.(oldDetail);
    await waitFor(() => expect(screen.queryByText("OLD-TENANT-INVOICE")).toBeNull());
    expect(screen.getByText("NEW-TENANT-INVOICE")).toBeInTheDocument();
  });


  it("exports only the selected tenant run through authenticated paginated API reads", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.startsWith("/api/v1/clients?")) return response({ items: [{
        id: run.client_id, display_name: "Synthetic Co", status: "active", created_at: run.created_at
      }], total_count: 1, limit: 100, offset: 0 });
      if (url === "/api/v1/reconciliation/runs?limit=100") return response({ items: [run], limit: 100, offset: 0 });
      if (url === "/api/v1/audit-events?limit=50&offset=0") return response({ items: [] });
      if (url.startsWith(`/api/v1/reconciliation/runs/${run.id}?`)) return response(detail);
      return response({ detail: "Unexpected request" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<PersistentReportsWorkspace session={session}/>);
    expect(await screen.findByText("SYN-001")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Export CSV" }));
    await waitFor(() => expect(downloadCsvFile).toHaveBeenCalledTimes(1));

    const runReads = fetchMock.mock.calls.filter(call =>
      String(call[0]).startsWith(`/api/v1/reconciliation/runs/${run.id}?`)
    );
    expect(runReads.length).toBeGreaterThanOrEqual(2);
    for (const call of runReads) {
      const headers = new Headers((call[1] as RequestInit | undefined)?.headers);
      expect(headers.get("Authorization")).toBe("Bearer synthetic-reports-token");
      expect(headers.get("X-Organization-ID")).toBe(session.organizationId);
    }
    expect(downloadCsvFile).toHaveBeenCalledWith(
      expect.any(Array),
      `finance-helper-run-${run.id.slice(0, 8)}.csv`
    );
  });

  it("resolves client names for saved runs beyond the first client page", async () => {
    const firstPage = Array.from({ length: 100 }, (_, index) => ({
      id: `a3000000-0000-4000-8000-${String(index + 1).padStart(12, "0")}`,
      display_name: `Client ${index + 1}`,
      status: "archived",
      created_at: run.created_at
    }));
    const lastClient = {
      id: "a3000000-0000-4000-8000-000000000101",
      display_name: "Client 101",
      status: "archived",
      created_at: run.created_at
    };
    const olderRun = { ...run, client_id: lastClient.id };
    const requestedUrls: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      requestedUrls.push(url);
      if (url === "/api/v1/clients?limit=100&offset=0") {
        return response({ items: firstPage, total_count: 101, limit: 100, offset: 0 });
      }
      if (url === "/api/v1/clients?limit=100&offset=100") {
        return response({ items: [lastClient], total_count: 101, limit: 100, offset: 100 });
      }
      if (url === "/api/v1/reconciliation/runs?limit=100") return response({ items: [olderRun], limit: 100, offset: 0 });
      if (url === "/api/v1/audit-events?limit=50&offset=0") return response({ items: [], limit: 50, offset: 0 });
      if (url === `/api/v1/reconciliation/runs/${olderRun.id}?limit=100&offset=0`) {
        return response({ ...detail, ...olderRun });
      }
      return response({ detail: `Unexpected request: ${url}` }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<PersistentReportsWorkspace session={session}/>);

    expect(await screen.findByRole("heading", { name: "Client 101" })).toBeInTheDocument();
    expect(requestedUrls).toContain("/api/v1/clients?limit=100&offset=100");
  });

});
