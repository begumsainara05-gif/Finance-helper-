import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { PersistentClientWorkspace } from "../../src/components/PersistentClientWorkspace";

const session = {
  accessToken: "synthetic-client-token",
  organizationId: "a1000000-0000-4000-8000-000000000001"
};
const client = {
  id: "a3000000-0000-4000-8000-000000000001",
  display_name: "Synthetic Trading Co",
  status: "active",
  created_at: "2026-12-10T08:00:00Z"
};
function response(payload: unknown, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => payload };
}

describe("persistent client workspace", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("loads saved clients, creates a workspace and archives it", async () => {
    const user = userEvent.setup();
    let activeClients = [{ ...client }];
    const calls: { url: string; method: string; init?: RequestInit }[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method || "GET";
      calls.push({ url, method, init });
      if (url.startsWith("/api/v1/clients?")) {
        return response({ items: activeClients, total_count: activeClients.length, limit: 25, offset: 0 });
      }
      if (url === "/api/v1/clients" && method === "POST") {
        const body = JSON.parse(String(init?.body));
        const created = { ...client, id: "a4000000-0000-4000-8000-000000000001", display_name: body.display_name };
        activeClients = [...activeClients, created];
        return response(created, 201);
      }
      if (url.endsWith("/archive") && method === "POST") {
        const id = url.split("/").at(-2);
        const found = activeClients.find(item => item.id === id)!;
        const archived = { ...found, status: "archived" };
        activeClients = activeClients.filter(item => item.id !== id);
        return response(archived);
      }
      return response({ detail: "Unexpected request" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<PersistentClientWorkspace session={session} canManage/>);
    expect(await screen.findByText("Synthetic Trading Co")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Add client" }));
    await user.type(screen.getByLabelText("Client / business name"), "  New   Synthetic Client ");
    await user.click(screen.getByRole("button", { name: "Create workspace" }));
    expect(await screen.findByText("New Synthetic Client")).toBeInTheDocument();
    expect(await screen.findByText(/Client workspace created/)).toBeInTheDocument();

    const existingRow = screen.getByText("Synthetic Trading Co").closest("tr");
    await user.click(existingRow!.querySelector("button")!);
    expect(screen.getByRole("button", { name: "Confirm" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByText(/archived/)).toBeInTheDocument();

    const createCall = calls.find(call => call.url === "/api/v1/clients" && call.method === "POST");
    expect(JSON.parse(String(createCall?.init?.body))).toEqual({ display_name: "New Synthetic Client" });
    const archiveCall = calls.find(call => call.url.endsWith("/archive"));
    expect(archiveCall?.method).toBe("POST");
    for (const call of calls.filter(item => item.url.startsWith("/api/v1/clients"))) {
      const headers = new Headers(call.init?.headers);
      expect(headers.get("Authorization")).toBe("Bearer synthetic-client-token");
      expect(headers.get("X-Organization-ID")).toBe(session.organizationId);
    }
  });

  it("hides create and archive controls from read-only organization roles", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => response({
      items: [{ ...client }], total_count: 1, limit: 25, offset: 0
    })));
    render(<PersistentClientWorkspace session={session} canManage={false}/>);
    expect(await screen.findByText("Synthetic Trading Co")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add client" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Archive/ })).not.toBeInTheDocument();
  });

  it("shows server authorization errors instead of pretending a write succeeded", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => response({ detail: "The organization role cannot perform this action." }, 403)));
    render(<PersistentClientWorkspace session={session} canManage/>);
    expect(await screen.findByRole("alert")).toHaveTextContent("The organization role cannot perform this action.");
  });
  it("does not apply a delayed client creation response to a newly selected organization", async () => {
    const user = userEvent.setup();
    const nextSession = { ...session, accessToken: "synthetic-next-client-token", organizationId: "b1000000-0000-4000-8000-000000000001" };
    const nextClient = { ...client, id: "b3000000-0000-4000-8000-000000000003", display_name: "Next Organization Client" };
    let resolveCreate: ((value: ReturnType<typeof response>) => void) | undefined;
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const token = new Headers(init?.headers).get("Authorization");
      if (url.startsWith("/api/v1/clients?")) {
        return Promise.resolve(response({
          items: token === "Bearer synthetic-client-token" ? [{ ...client }] : [nextClient],
          total_count: 1, limit: 25, offset: 0
        }));
      }
      if (url === "/api/v1/clients" && init?.method === "POST") {
        return new Promise(resolve => { resolveCreate = resolve; });
      }
      return Promise.resolve(response({ detail: "Unexpected request" }, 404));
    });
    vi.stubGlobal("fetch", fetchMock);

    const { rerender } = render(<PersistentClientWorkspace session={session} canManage/>);
    expect(await screen.findByText("Synthetic Trading Co")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Add client" }));
    await user.type(screen.getByLabelText("Client / business name"), "Old Tenant New Client");
    await user.click(screen.getByRole("button", { name: "Create workspace" }));
    await waitFor(() => expect(resolveCreate).toBeDefined());

    rerender(<PersistentClientWorkspace session={nextSession} canManage/>);
    expect(await screen.findByText("Next Organization Client")).toBeInTheDocument();

    resolveCreate?.(response({ ...client, id: "b4000000-0000-4000-8000-000000000004", display_name: "Old Tenant New Client" }, 201));
    await waitFor(() => expect(screen.queryByText("Client workspace created and recorded in the audit history.")).toBeNull());
    expect(screen.getByText("Next Organization Client")).toBeInTheDocument();
    expect(screen.queryByText("Old Tenant New Client")).toBeNull();
  });

  it("does not apply a delayed archive response to a newly selected organization", async () => {
    const user = userEvent.setup();
    const nextSession = { ...session, accessToken: "synthetic-next-client-token", organizationId: "b1000000-0000-4000-8000-000000000001" };
    const nextClient = { ...client, id: "b3000000-0000-4000-8000-000000000003", display_name: "Next Organization Client" };
    let resolveArchive: ((value: ReturnType<typeof response>) => void) | undefined;
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const token = new Headers(init?.headers).get("Authorization");
      if (url.startsWith("/api/v1/clients?")) {
        return Promise.resolve(response({
          items: token === "Bearer synthetic-client-token" ? [{ ...client }] : [nextClient],
          total_count: 1, limit: 25, offset: 0
        }));
      }
      if (url.endsWith("/archive") && init?.method === "POST") {
        return new Promise(resolve => { resolveArchive = resolve; });
      }
      return Promise.resolve(response({ detail: "Unexpected request" }, 404));
    });
    vi.stubGlobal("fetch", fetchMock);

    const { rerender } = render(<PersistentClientWorkspace session={session} canManage/>);
    expect(await screen.findByText("Synthetic Trading Co")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Archive" }));
    await user.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(resolveArchive).toBeDefined());

    rerender(<PersistentClientWorkspace session={nextSession} canManage/>);
    expect(await screen.findByText("Next Organization Client")).toBeInTheDocument();

    resolveArchive?.(response({ ...client, status: "archived" }, 200));
    await waitFor(() => expect(screen.queryByText(/Synthetic Trading Co.*archived/)).toBeNull());
    expect(screen.getByText("Next Organization Client")).toBeInTheDocument();
    expect(screen.queryByText("Synthetic Trading Co")).toBeNull();
  });

});
