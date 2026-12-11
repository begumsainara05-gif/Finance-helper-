import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { PersistentExceptionWorkspace } from "../../src/components/PersistentExceptionWorkspace";

const session = {
  accessToken: "synthetic-token",
  organizationId: "a1000000-0000-4000-8000-000000000001"
};
const caseId = "a2000000-0000-4000-8000-000000000001";
const caseItem = {
  id: caseId,
  client_id: "a3000000-0000-4000-8000-000000000001",
  client_name: "Synthetic CA Client",
  reconciliation_run_id: "a4000000-0000-4000-8000-000000000001",
  case_key: "reconciliation:synthetic-result-key",
  status: "open",
  created_at: "2026-12-10T08:00:00Z",
  difference_summary: {
    match_key: { supplier_gstin: "18AABCA1234F1Z5", document_type: "invoice", invoice_number: "SYN-100" },
    differences: [{ field: "taxable_value", gstr2b_value: "1000.00", purchase_value: "900.00" }],
    explanation: "Synthetic test difference."
  }
};
function response(payload: unknown, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => payload };
}

describe("persistent exception workspace", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("loads tenant cases, saves comments and status transitions, and refreshes audit history", async () => {
    const user = userEvent.setup();
    const calls: { url: string; method: string }[] = [];
    let currentStatus = "open";
    let assignmentStatus: "none" | "active" | "revoked" = "none";
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method || "GET";
      calls.push({ url, method });
      if (url === "/api/v1/auth/organizations/" + session.organizationId + "/members") {
        return response({ items: [{ user_id: "a8000000-0000-4000-8000-000000000001", role: "reviewer", label: "Reviewer · 000001" }] });
      }
      if (url === `/api/v1/exceptions/${caseId}/assign` && method === "POST") {
        assignmentStatus = "active";
        return response({ id: "a9000000-0000-4000-8000-000000000001", assigned_user_id: "a8000000-0000-4000-8000-000000000001", assigned_by_user_id: "a6000000-0000-4000-8000-000000000001", status: "active", assigned_at: "2026-12-10T08:02:00Z", revoked_at: null }, 201);
      }
      if (url === `/api/v1/exceptions/${caseId}/assignments?limit=50&offset=0`) {
        return response({ items: assignmentStatus !== "none" ? [{ id: "a9000000-0000-4000-8000-000000000001", assigned_user_id: "a8000000-0000-4000-8000-000000000001", assigned_by_user_id: "a6000000-0000-4000-8000-000000000001", status: assignmentStatus, assigned_at: "2026-12-10T08:02:00Z", revoked_at: assignmentStatus === "revoked" ? "2026-12-10T08:03:00Z" : null }] : [], total_count: assignmentStatus !== "none" ? 1 : 0, limit: 50, offset: 0 });
      }
      if (url === `/api/v1/exceptions/${caseId}/assignments/a9000000-0000-4000-8000-000000000001/revoke` && method === "POST") {
        assignmentStatus = "revoked";
        return response({ id: "a9000000-0000-4000-8000-000000000001", assigned_user_id: "a8000000-0000-4000-8000-000000000001", assigned_by_user_id: "a6000000-0000-4000-8000-000000000001", status: "revoked", assigned_at: "2026-12-10T08:02:00Z", revoked_at: "2026-12-10T08:03:00Z" });
      }
      if (url.startsWith("/api/v1/exceptions?")) {
        return response({ items: [{ ...caseItem, status: currentStatus }], limit: 50, offset: 0 });
      }
      if (url === `/api/v1/exceptions/${caseId}/comments` && method === "GET") {
        return response({ items: [] });
      }
      if (url === `/api/v1/exceptions/${caseId}/comments` && method === "POST") {
        const body = JSON.parse(String(init?.body));
        return response({ id: "a5000000-0000-4000-8000-000000000001", author_user_id: "a6000000-0000-4000-8000-000000000001", body: body.body, created_at: "2026-12-10T08:01:00Z" }, 201);
      }
      if (url === `/api/v1/exceptions/${caseId}/status` && method === "PATCH") {
        currentStatus = JSON.parse(String(init?.body)).status;
        return response({ id: caseId, status: currentStatus });
      }
      if (url.startsWith("/api/v1/audit-events?")) {
        return response({ items: [{ id: "a7000000-0000-4000-8000-000000000001", actor_user_id: "a6000000-0000-4000-8000-000000000001", event_type: "exception.comment_added", entity_type: "exception_case", entity_id: caseId, event_data: { comment_id: "synthetic" }, occurred_at: "2026-12-10T08:01:00Z" }] });
      }
      return response({ detail: `Unexpected request: ${method} ${url}` }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<PersistentExceptionWorkspace session={session} search="" onSearch={vi.fn()} />);
    expect(await screen.findByRole("heading", { name: "SYN-100" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /All loaded/ })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getAllByText(/Synthetic CA Client/).length).toBeGreaterThan(0);
    expect(screen.getByText("Synthetic test difference.")).toBeInTheDocument();
    await user.selectOptions(await screen.findByRole("combobox", { name: "Assign to member" }), "a8000000-0000-4000-8000-000000000001");
    await user.click(screen.getByRole("button", { name: "Save assignment" }));
    expect(await screen.findByText(/Assignment saved/)).toBeInTheDocument();
    expect(await screen.findByText("Active assignment")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Revoke" }));
    expect(await screen.findByText(/Assignment revoked and recorded/)).toBeInTheDocument();
    expect(await screen.findByText("Revoked assignment")).toBeInTheDocument();
    expect(calls.some(call => call.url === `/api/v1/exceptions/${caseId}/assign` && call.method === "POST")).toBe(true);
    expect(calls.some(call => call.url.endsWith("/assignments/a9000000-0000-4000-8000-000000000001/revoke") && call.method === "POST")).toBe(true);


    await user.type(screen.getByRole("textbox", { name: "Review note" }), "Checked against source document.");
    await user.click(screen.getByRole("button", { name: "Save comment" }));
    expect(await screen.findByText("Checked against source document.")).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Review status"), "in_review");
    await waitFor(() => expect(screen.getByLabelText("Review status")).toHaveValue("in_review"));
    await user.click(within(screen.getByLabelText("Filter loaded exception cases")).getByRole("button", { name: /In review/ }));
    expect(within(screen.getByLabelText("Filter loaded exception cases")).getByRole("button", { name: /In review/ })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("exception comment_added")).toBeInTheDocument();
    expect(calls.some(call => call.url === `/api/v1/exceptions/${caseId}/comments` && call.method === "POST")).toBe(true);
    expect(calls.some(call => call.url === `/api/v1/exceptions/${caseId}/status` && call.method === "PATCH")).toBe(true);
    for (const call of calls) {
      if (call.url.startsWith("/api/v1/")) {
        const request = fetchMock.mock.calls.find(([url, init]) => String(url) === call.url && (init?.method || "GET") === call.method);
        expect(request).toBeDefined();
      }
    }
  });

  it("keeps the exception queue usable when audit history is denied", async () => {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.startsWith("/api/v1/exceptions?")) return response({ items: [caseItem], limit: 50, offset: 0 });
    if (url === `/api/v1/exceptions/${caseId}/assignments?limit=50&offset=0`) return response({ items: [], total_count: 0, limit: 50, offset: 0 });
    if (url.startsWith("/api/v1/audit-events?")) return response({ detail: "Audit permission denied." }, 403);
    if (url.includes("/comments")) return response({ items: [] });
    if (url.includes("/auth/organizations/")) return response({ detail: "Member directory restricted." }, 403);
    return response({ detail: "Unexpected request." }, 404);
  }));
  render(<PersistentExceptionWorkspace session={session} search="" onSearch={vi.fn()} />);
  expect(await screen.findByRole("heading", { name: "SYN-100" })).toBeInTheDocument();
    expect(await screen.findByText(/Queue is available, but audit history could not load/)).toBeInTheDocument();
  });
  it("does not display a comment response from a previous organization after switching tenants", async () => {
    const user = userEvent.setup();
    const oldCaseId = "a2000000-0000-4000-8000-000000000011";
    const newCaseId = "a2000000-0000-4000-8000-000000000022";
    const oldCase = { ...caseItem, id: oldCaseId, difference_summary: { ...caseItem.difference_summary, match_key: { ...caseItem.difference_summary.match_key, invoice_number: "OLD-TENANT-CASE" } } };
    const newCase = { ...caseItem, id: newCaseId, difference_summary: { ...caseItem.difference_summary, match_key: { ...caseItem.difference_summary.match_key, invoice_number: "NEW-TENANT-CASE" } } };
    let resolveOldComment: ((value: ReturnType<typeof response>) => void) | undefined;
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const token = new Headers(init?.headers).get("Authorization");
      if (url.startsWith("/api/v1/exceptions?")) {
        return Promise.resolve(response({ items: [token === "Bearer synthetic-token" ? oldCase : newCase], limit: 50, offset: 0 }));
      }
      if (url.startsWith("/api/v1/auth/organizations/")) return Promise.resolve(response({ detail: "Member directory restricted." }, 403));
      if (url.startsWith("/api/v1/audit-events?")) return Promise.resolve(response({ items: [] }));
      if (url.endsWith("/comments") && (init?.method || "GET") === "GET") return Promise.resolve(response({ items: [] }));
      if (url === `/api/v1/exceptions/${oldCaseId}/comments` && init?.method === "POST") {
        return new Promise(resolve => { resolveOldComment = resolve; });
      }
      return Promise.resolve(response({ detail: "Unexpected request." }, 404));
    });
    vi.stubGlobal("fetch", fetchMock);

    const { rerender } = render(<PersistentExceptionWorkspace session={session} search="" onSearch={vi.fn()}/>);
    expect(await screen.findByRole("heading", { name: "OLD-TENANT-CASE" })).toBeInTheDocument();
    await user.type(screen.getByRole("textbox", { name: "Review note" }), "OLD TENANT COMMENT");
    await user.click(screen.getByRole("button", { name: "Save comment" }));
    await waitFor(() => expect(resolveOldComment).toBeDefined());

    const nextSession = { ...session, accessToken: "synthetic-next-tenant-token", organizationId: "b1000000-0000-4000-8000-000000000001" };
    rerender(<PersistentExceptionWorkspace session={nextSession} search="" onSearch={vi.fn()}/>);
    expect(await screen.findByRole("heading", { name: "NEW-TENANT-CASE" })).toBeInTheDocument();

    resolveOldComment?.(response({
      id: "a5000000-0000-4000-8000-000000000011",
      author_user_id: "a6000000-0000-4000-8000-000000000011",
      body: "OLD TENANT COMMENT",
      created_at: "2026-12-10T08:01:00Z"
    }, 201));
    await waitFor(() => expect(screen.queryByText("OLD TENANT COMMENT")).toBeNull());
    expect(screen.getByRole("heading", { name: "NEW-TENANT-CASE" })).toBeInTheDocument();
  });
  it("does not apply an assignment response after switching to another case", async () => {
    const user = userEvent.setup();
    const secondCase = {
      ...caseItem,
      id: "a2000000-0000-4000-8000-000000000099",
      difference_summary: {
        ...caseItem.difference_summary,
        match_key: { ...caseItem.difference_summary.match_key, invoice_number: "SYN-200" }
      }
    };
    let resolveAssignment: ((value: ReturnType<typeof response>) => void) | undefined;
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method || "GET";
      if (url.startsWith("/api/v1/exceptions?")) {
        return Promise.resolve(response({ items: [caseItem, secondCase], limit: 50, offset: 0 }));
      }
      if (url.startsWith("/api/v1/auth/organizations/")) {
        return Promise.resolve(response({ items: [{ user_id: "a8000000-0000-4000-8000-000000000001", role: "reviewer", label: "Reviewer · 000001" }] }));
      }
      if (url.endsWith("/assignments?limit=50&offset=0")) {
        return Promise.resolve(response({ items: [], total_count: 0, limit: 50, offset: 0 }));
      }
      if (url.endsWith("/comments")) return Promise.resolve(response({ items: [] }));
      if (url.startsWith("/api/v1/audit-events?")) return Promise.resolve(response({ items: [] }));
      if (url === "/api/v1/exceptions/" + caseId + "/assign" && method === "POST") {
        return new Promise(resolve => { resolveAssignment = resolve; });
      }
      return Promise.resolve(response({ detail: "Unexpected request." }, 404));
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<PersistentExceptionWorkspace session={session} search="" onSearch={vi.fn()} />);
    expect(await screen.findByRole("heading", { name: "SYN-100" })).toBeInTheDocument();
    await user.selectOptions(await screen.findByRole("combobox", { name: "Assign to member" }), "a8000000-0000-4000-8000-000000000001");
    await user.click(screen.getByRole("button", { name: "Save assignment" }));
    await waitFor(() => expect(resolveAssignment).toBeDefined());

    await user.click(screen.getByRole("button", { name: /SYN-200/ }));
    expect(await screen.findByRole("heading", { name: "SYN-200" })).toBeInTheDocument();
    resolveAssignment?.(response({
      id: "a9000000-0000-4000-8000-000000000001",
      assigned_user_id: "a8000000-0000-4000-8000-000000000001",
      assigned_by_user_id: "a6000000-0000-4000-8000-000000000001",
      status: "active",
      assigned_at: "2026-12-11T08:00:00Z",
      revoked_at: null
    }, 201));

    await waitFor(() => expect(screen.queryByText("Assignment saved. The target must be an active member of this organization.")).toBeNull());
    expect(screen.queryByText("Active assignment")).toBeNull();
    expect(screen.getByRole("heading", { name: "SYN-200" })).toBeInTheDocument();
  });
  it("loads older assignment history pages without replacing the first page", async () => {
    const user = userEvent.setup();
    const first = {
      id: "a9000000-0000-4000-8000-000000000001",
      assigned_user_id: "a8000000-0000-4000-8000-000000000001",
      assigned_by_user_id: "a7000000-0000-4000-8000-000000000001",
      status: "revoked" as const,
      assigned_at: "2026-12-10T08:00:00Z",
      revoked_at: "2026-12-10T08:05:00Z"
    };
    const second = {
      ...first,
      id: "a9000000-0000-4000-8000-000000000002",
      assigned_user_id: "b8000000-0000-4000-8000-000000000002"
    };
    const calls: string[] = [];
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      calls.push(url);
      if (url.startsWith("/api/v1/exceptions?")) return Promise.resolve(response({ items: [caseItem], limit: 50, offset: 0 }));
      if (url.startsWith("/api/v1/auth/organizations/")) return Promise.resolve(response({ detail: "Member directory restricted." }, 403));
      if (url === "/api/v1/exceptions/" + caseId + "/comments") return Promise.resolve(response({ items: [] }));
      if (url === "/api/v1/exceptions/" + caseId + "/assignments?limit=50&offset=0") {
        return Promise.resolve(response({ items: [first], total_count: 2, limit: 50, offset: 0 }));
      }
      if (url === "/api/v1/exceptions/" + caseId + "/assignments?limit=50&offset=1") {
        return Promise.resolve(response({ items: [second], total_count: 2, limit: 50, offset: 1 }));
      }
      if (url.startsWith("/api/v1/audit-events?")) return Promise.resolve(response({ items: [] }));
      return Promise.resolve(response({ detail: "Unexpected request." }, 404));
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<PersistentExceptionWorkspace session={session} search="" onSearch={vi.fn()} />);
    expect(await screen.findByText("Member · a8000000")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Load older assignments" }));
    expect(await screen.findByText("Member · b8000000")).toBeInTheDocument();
    expect(screen.getByText("Member · a8000000")).toBeInTheDocument();
    expect(calls).toContain("/api/v1/exceptions/" + caseId + "/assignments?limit=50&offset=1");
    expect(screen.queryByRole("button", { name: "Load older assignments" })).toBeNull();
  });

});
