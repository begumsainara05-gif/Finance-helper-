import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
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
      if (url === "/api/v1/clients?limit=100&offset=0&status=active") return response({
        items: [{ id: run.client_id, display_name: "Synthetic Practice Client", status: "active", created_at: run.created_at }],
        total_count: 7, limit: 100, offset: 0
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

    const onNavigate = vi.fn();\n    render(<PersistentOverviewWorkspace session={session} onNavigate={onNavigate}/>);
    expect(await screen.findByText("7")).toBeInTheDocument();
    expect((await screen.findAllByText("Synthetic Practice Client")).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("2")).toBeInTheDocument();
    expect(screen.getAllByText("1").length).toBeGreaterThan(0);\n    fireEvent.click(screen.getByRole("button", { name: /Manage clients/ }));\n    expect(onNavigate).toHaveBeenCalledWith("Clients");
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
});
