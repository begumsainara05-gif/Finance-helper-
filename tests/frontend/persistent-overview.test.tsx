import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { PersistentOverviewWorkspace } from "../../src/components/PersistentOverviewWorkspace";

const session = { accessToken: "synthetic-overview-token", organizationId: "a1000000-0000-4000-8000-000000000001" };
const run = {
  id: "b3000000-0000-4000-8000-000000000001",
  client_id: "a3000000-0000-4000-8000-000000000001",
  rules_version: "rules-v0.1",
  status: "completed",
  result_count: 3,
  created_at: "2026-12-10T08:00:00Z",
  completed_at: "2026-12-10T08:01:00Z"
};
function response(payload: unknown, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => payload };
}

describe("persistent overview workspace", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("renders organization-scoped persisted metrics and recent runs", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/v1/clients?limit=100&offset=0") return response({
        items: [{ id: run.client_id, display_name: "Synthetic Practice Client", status: "active", created_at: run.created_at }],
        total_count: 1, limit: 100, offset: 0
      });
      if (url === "/api/v1/clients?limit=1&offset=0&status=active") return response({
        items: [{ id: run.client_id, display_name: "Synthetic Practice Client", status: "active", created_at: run.created_at }],
        total_count: 7, limit: 1, offset: 0
      });
      if (url === "/api/v1/reconciliation/runs?limit=100") return response({ items: [run], limit: 100, offset: 0 });
      if (url === "/api/v1/exceptions?status=open&limit=100&offset=0") return response({ items: [
        { id: "case-1", client_id: run.client_id, client_name: "Synthetic Practice Client", reconciliation_run_id: run.id, case_key: "case-1", status: "open", created_at: run.created_at }
      ], limit: 100, offset: 0 });
      if (url === `/api/v1/reconciliation/runs/${run.id}?limit=100&offset=0`) return response({
        ...run, category_counts: { exact: 2 }, exception_count: 1, matches: []
      });
      return response({ detail: "Unexpected request" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const onNavigate = vi.fn();
    render(<PersistentOverviewWorkspace session={session} onNavigate={onNavigate} selectedMonth="2026-12"/>);
    expect(await screen.findByText("7")).toBeInTheDocument();
    expect((await screen.findAllByText("Synthetic Practice Client")).length).toBeGreaterThanOrEqual(2);
    expect(await screen.findByRole("button", { name: /Exact matches · latest run: 2/ })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: /Open cases · selected month: 1/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Manage clients/ }));
    expect(onNavigate).toHaveBeenCalledWith("Clients");
    fireEvent.click(screen.getByRole("button", { name: /Reconciliation runs/ }));
    expect(onNavigate).toHaveBeenCalledWith("Reports");
    fireEvent.click(screen.getByRole("button", { name: /Exact matches/ }));
    expect(onNavigate).toHaveBeenCalledWith("Reports");
    fireEvent.click(screen.getByRole("button", { name: /Open cases/ }));
    expect(onNavigate).toHaveBeenCalledWith("Exceptions");
    for (const call of fetchMock.mock.calls) {
      const headers = new Headers((call[1] as RequestInit | undefined)?.headers);
      expect(headers.get("Authorization")).toBe("Bearer synthetic-overview-token");
      expect(headers.get("X-Organization-ID")).toBe(session.organizationId);
    }
  });

  it("does not turn a denied exceptions endpoint into a zero count", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.startsWith("/api/v1/clients?")) return response({ items: [], total_count: 0, limit: 100, offset: 0 });
      if (url === "/api/v1/reconciliation/runs?limit=100") return response({ items: [], limit: 100, offset: 0 });
      if (url.startsWith("/api/v1/exceptions?")) return response({ detail: "Exception access denied." }, 403);
      return response({}, 404);
    }));
    render(<PersistentOverviewWorkspace session={session} onNavigate={vi.fn()}/>);
    expect(await screen.findByRole("alert")).toHaveTextContent("Exception access denied.");
    expect(screen.getAllByText("0").length).toBeGreaterThan(0);
  });
  it("loads older pages before calculating selected-month metrics", async () => {
    const recentRuns = Array.from({ length: 100 }, (_, index) => ({
      ...run,
      id: `b3000000-0000-4000-8000-${String(index + 100).padStart(12, "0")}`,
      created_at: "2026-11-10T08:00:00Z"
    }));
    const olderRun = { ...run, id: "b3000000-0000-4000-8000-000000000099", created_at: "2026-10-10T08:00:00Z" };
    const recentCases = Array.from({ length: 100 }, (_, index) => ({
      id: `case-${index}`, client_id: run.client_id, client_name: "Recent Client",
      reconciliation_run_id: run.id, case_key: `case-${index}`, status: "open",
      created_at: "2026-11-12T08:00:00Z"
    }));
    const olderCase = {
      id: "older-case", client_id: run.client_id, client_name: "October Client",
      reconciliation_run_id: olderRun.id, case_key: "older-case", status: "open",
      created_at: "2026-10-12T08:00:00Z"
    };
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.startsWith("/api/v1/clients?")) return response({ items: [], total_count: 0, limit: 100, offset: 0 });
      if (url === "/api/v1/reconciliation/runs?limit=100") return response({ items: recentRuns, total_count: 101, limit: 100, offset: 0 });
      if (url === "/api/v1/reconciliation/runs?limit=100&offset=100") return response({ items: [olderRun], total_count: 101, limit: 100, offset: 100 });
      if (url === "/api/v1/exceptions?status=open&limit=100&offset=0") return response({ items: recentCases, total_count: 101, limit: 100, offset: 0 });
      if (url === "/api/v1/exceptions?status=open&limit=100&offset=100") return response({ items: [olderCase], total_count: 101, limit: 100, offset: 100 });
      if (url.startsWith(`/api/v1/reconciliation/runs/${olderRun.id}?`)) return response({
        ...olderRun, category_counts: { exact: 7 }, exception_count: 1, matches: []
      });
      return response({ detail: "Unexpected request" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const { container } = render(
      <PersistentOverviewWorkspace session={session} onNavigate={vi.fn()} selectedMonth="2026-10"/>
    );

    await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => String(url).includes("offset=100"))).toBe(true));
    await waitFor(() => expect(container.querySelectorAll(".stat-card")[1]).toHaveTextContent("1"));
    await waitFor(() => expect(container.querySelectorAll(".stat-card")[2]).toHaveTextContent("7"));
    expect(container.querySelectorAll(".stat-card")[3]).toHaveTextContent("1");
    expect(screen.getByText(/paginated organization records/)).toBeInTheDocument();
  });

  it("filters saved runs and open cases by the selected reporting month", async () => {
    const octoberRun = { ...run, id: "b3000000-0000-4000-8000-000000000010", created_at: "2026-10-10T08:00:00Z" };
    const novemberRun = { ...run, id: "b3000000-0000-4000-8000-000000000011", created_at: "2026-11-10T08:00:00Z" };
    const onMonthChange = vi.fn();
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.startsWith("/api/v1/clients?")) return response({ items: [], total_count: 0, limit: 100, offset: 0 });
      if (url === "/api/v1/reconciliation/runs?limit=100") return response({ items: [novemberRun, octoberRun], limit: 100, offset: 0 });
      if (url === "/api/v1/exceptions?status=open&limit=100&offset=0") return response({ items: [
        { id: "oct-case", client_id: run.client_id, client_name: "October Client", reconciliation_run_id: octoberRun.id, case_key: "oct", status: "open", created_at: "2026-10-12T08:00:00Z" },
        { id: "nov-case", client_id: run.client_id, client_name: "November Client", reconciliation_run_id: novemberRun.id, case_key: "nov", status: "open", created_at: "2026-11-12T08:00:00Z" }
      ], limit: 100, offset: 0 });
      if (url.startsWith("/api/v1/reconciliation/runs/")) {
        const isOctober = url.includes(octoberRun.id);
        return response({ ...(isOctober ? octoberRun : novemberRun), category_counts: { exact: isOctober ? 1 : 2 }, exception_count: 1, matches: [] });
      }
      return response({ detail: "Unexpected request" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);
    const { container, rerender } = render(<PersistentOverviewWorkspace session={session} onNavigate={vi.fn()} selectedMonth="2026-11" onMonthChange={onMonthChange}/>);
    const selector = await screen.findByRole("combobox", { name: "Practice overview month" });
    expect(selector).toHaveValue("2026-11");
    await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => String(url).includes(novemberRun.id))).toBe(true));
    fireEvent.change(selector, { target: { value: "2026-10" } });
    expect(onMonthChange).toHaveBeenCalledWith("2026-10");
    rerender(<PersistentOverviewWorkspace session={session} onNavigate={vi.fn()} selectedMonth="2026-10" onMonthChange={onMonthChange}/>);
    await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => String(url).includes(octoberRun.id))).toBe(true));
    const cards = container.querySelectorAll(".stat-card");
    await waitFor(() => expect(cards[1]).toHaveTextContent("1"));
    expect(cards[2]).toHaveTextContent("1");
    expect(cards[3]).toHaveTextContent("1");
  });

  it("resolves archived client names in the overview when their records are beyond the first page", async () => {
    const firstPage = Array.from({ length: 100 }, (_, index) => ({
      id: `a3000000-0000-4000-8000-${String(index + 1).padStart(12, "0")}`,
      display_name: `Client ${index + 1}`,
      status: "active",
      created_at: run.created_at
    }));
    const archivedClient = {
      id: "a3000000-0000-4000-8000-000000000101",
      display_name: "Archived Client 101",
      status: "archived",
      created_at: run.created_at
    };
    const archivedRun = { ...run, client_id: archivedClient.id };
    const requestedUrls: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      requestedUrls.push(url);
      if (url === "/api/v1/clients?limit=100&offset=0") {
        return response({ items: firstPage, total_count: 101, limit: 100, offset: 0 });
      }
      if (url === "/api/v1/clients?limit=100&offset=100") {
        return response({ items: [archivedClient], total_count: 101, limit: 100, offset: 100 });
      }
      if (url === "/api/v1/clients?limit=1&offset=0&status=active") {
        return response({ items: [firstPage[0]], total_count: 100, limit: 1, offset: 0 });
      }
      if (url === "/api/v1/reconciliation/runs?limit=100") return response({ items: [archivedRun], limit: 100, offset: 0 });
      if (url === "/api/v1/exceptions?status=open&limit=100&offset=0") return response({ items: [], limit: 100, offset: 0 });
      if (url === `/api/v1/reconciliation/runs/${archivedRun.id}?limit=100&offset=0`) {
        return response({ ...archivedRun, category_counts: { exact: 1 }, exception_count: 0, matches: [] });
      }
      return response({ detail: `Unexpected request: ${url}` }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<PersistentOverviewWorkspace session={session} onNavigate={vi.fn()} selectedMonth="2026-12"/>);

    expect((await screen.findAllByText("Archived Client 101")).length).toBeGreaterThanOrEqual(2);
    expect(requestedUrls).toContain("/api/v1/clients?limit=100&offset=100");
  });

});
