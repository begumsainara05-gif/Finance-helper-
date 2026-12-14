import { describe, expect, it, vi, afterEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

vi.mock("../../src/auth/FinanceAuthProvider", () => ({
  useFinanceAuth: () => ({
    accessToken: "synthetic-session-token",
    organizationId: "a1000000-0000-4000-8000-000000000001"
  })
}));

import { ReconciliationWorkspace } from "../../src/components/ReconciliationWorkspace";

const clientId = "a3000000-0000-4000-8000-000000000001";
const runId = "a4000000-0000-4000-8000-000000000001";

function apiResponse(payload: unknown, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => payload };
}

const savedImport = (source_type: "gstr2b" | "purchase_register", id: string) => ({
  id,
  client_id: clientId,
  source_type,
  status: "completed",
  valid_record_count: 1,
  invalid_record_count: 0,
  failure_code: null,
  validation_summary: { errors: [], errors_truncated: false },
  idempotent_replay: false,
  original_file_bytes_retained: false
});

describe("persistent reconciliation workflow", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("persists both imports, creates a run, loads saved lineage and refreshes history", async () => {
    const user = userEvent.setup();
    const imports = [
      savedImport("gstr2b", "a5000000-0000-4000-8000-000000000001"),
      savedImport("purchase_register", "a6000000-0000-4000-8000-000000000001")
    ];
    const requests: { url: string; init?: RequestInit }[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      requests.push({ url, init });
      if (url === "/api/v1/health") return apiResponse({ status: "ok" });
      if (url.startsWith("/api/v1/clients")) {
        return apiResponse({ items: [{ id: clientId, display_name: "Synthetic Test Client", status: "active", created_at: "2026-01-01T00:00:00Z" }] });
      }
      if (url.startsWith("/api/v1/imports?") && (!init || init.method === "GET")) {
        return apiResponse({ items: imports });
      }
      if (url.startsWith("/api/v1/imports?") && init?.method === "POST") {
        const sourceType = url.includes("source_type=gstr2b") ? "gstr2b" : "purchase_register";
        return apiResponse(imports.find(item => item.source_type === sourceType));
      }
      if (url === "/api/v1/reconciliation/runs" && init?.method === "POST") {
        return apiResponse({ id: runId, status: "completed", result_count: 1, category_counts: { exact: 1 }, rules_version: "test-rules-v1" }, 201);
      }
      if (url.startsWith(`/api/v1/reconciliation/runs/`)) {
        return apiResponse({
          id: runId,
          client_id: clientId,
          rules_version: "test-rules-v1",
          status: "completed",
          result_count: 1,
          category_counts: { exact: 1 },
          exception_count: 0,
          matches: [{
            id: "a7000000-0000-4000-8000-000000000001",
            classification: "exact",
            difference_summary: {
              match_key: { supplier_gstin: "18AABCA1234F1Z5", document_type: "invoice", invoice_number: "INV-100" },
              differences: [],
              explanation: "All compared fields match.",
              gstr2b_source_rows: [2],
              purchase_source_rows: [2],
              gstr2b_source_record_ids: ["a8000000-0000-4000-8000-000000000001"],
              purchase_source_record_ids: ["a9000000-0000-4000-8000-000000000001"]
            }
          }]
        });
      }
      if (url.startsWith("/api/v1/reconciliation/runs?")) {
        return apiResponse({ items: [{ id: runId, client_id: clientId, status: "completed", result_count: 1, created_at: "2026-12-10T00:00:00Z", completed_at: "2026-12-10T00:00:01Z" }] });
      }
      return apiResponse({ detail: `Unexpected request: ${url}` }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("crypto", {
      subtle: { digest: vi.fn(async () => new Uint8Array(32).buffer) }
    });

    const { container } = render(<ReconciliationWorkspace onResult={vi.fn()} />);
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Persistent client workspace" })).toHaveValue(clientId));

    const inputs = container.querySelectorAll<HTMLInputElement>('input[type="file"]');
    await user.upload(inputs[0], new File(["synthetic-gstr"], "gstr2b.csv", { type: "text/csv" }));
    await user.upload(inputs[1], new File(["synthetic-purchase"], "purchase.csv", { type: "text/csv" }));
    await user.click(screen.getByRole("button", { name: "Save imports & run reconciliation" }));

    expect(await screen.findByRole("heading", { name: "Saved reconciliation workpaper" })).toBeInTheDocument();
    expect(screen.getByText("INV-100")).toBeInTheDocument();
    expect(screen.getByText(/Saved run/)).toBeInTheDocument();
    expect(screen.getByText("SAVED")).toBeInTheDocument();
    expect(await screen.findByText("Synthetic Test Client · server-backed records")).toBeInTheDocument();

    const importRequests = requests.filter(item => item.url.startsWith("/api/v1/imports?") && item.init?.method === "POST");
    expect(importRequests).toHaveLength(2);
    for (const request of importRequests) {
      const headers = new Headers(request.init?.headers);
      expect(headers.get("Authorization")).toBe("Bearer synthetic-session-token");
      expect(headers.get("X-Organization-ID")).toBe("a1000000-0000-4000-8000-000000000001");
      expect(headers.get("Idempotency-Key")).toMatch(/^fh-(gstr2b|purchase_register)-/);
      expect(headers.get("Content-Type")).toBe("text/csv");
    }
    expect(requests.some(item => item.url === "/api/v1/reconciliation/runs" && item.init?.method === "POST")).toBe(true);
    expect(requests.some(item => item.url.includes(`/api/v1/reconciliation/runs/${runId}?limit=100&offset=0`))).toBe(true);
  });
  it("loads active client choices beyond the first server page", async () => {
    const firstPage = Array.from({ length: 100 }, (_, index) => ({
      id: `a3000000-0000-4000-8000-${String(index + 1).padStart(12, "0")}`,
      display_name: `Client ${index + 1}`,
      status: "active",
      created_at: "2026-01-01T00:00:00Z"
    }));
    const lastClient = {
      id: "a3000000-0000-4000-8000-000000000101",
      display_name: "Client 101",
      status: "active",
      created_at: "2026-01-01T00:00:00Z"
    };
    const requestedUrls: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      requestedUrls.push(url);
      if (url === "/api/v1/health") return apiResponse({ status: "ok" });
      if (url === "/api/v1/clients?limit=100&offset=0&status=active") {
        return apiResponse({ items: firstPage, total_count: 101, limit: 100, offset: 0 });
      }
      if (url === "/api/v1/clients?limit=100&offset=100&status=active") {
        return apiResponse({ items: [lastClient], total_count: 101, limit: 100, offset: 100 });
      }
      if (url.startsWith("/api/v1/imports?")) return apiResponse({ items: [] });
      if (url.startsWith("/api/v1/reconciliation/runs?")) return apiResponse({ items: [], total_count: 0, limit: 100, offset: 0 });
      return apiResponse({ detail: `Unexpected request: ${url}` }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<ReconciliationWorkspace onResult={vi.fn()} />);

    const selector = await screen.findByRole("combobox", { name: "Persistent client workspace" });
    expect(await screen.findByRole("option", { name: "Client 101" })).toBeInTheDocument();
    expect(selector.querySelectorAll("option")).toHaveLength(102);
    expect(requestedUrls).toContain("/api/v1/clients?limit=100&offset=100&status=active");
  });

});
