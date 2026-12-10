import { describe, expect, it, vi, afterEach } from "vitest";
import { financeApi, FinanceApiError } from "../../src/api/financeApi";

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
  it("attaches bearer and organization headers to tenant-scoped reads", async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => response({ items: [] }));
    vi.stubGlobal("fetch", fetchMock);

    await financeApi.listClients(session);

    const [url, init] = fetchMock.mock.calls[0];
    const headers = new Headers((init as RequestInit).headers);
    expect(url).toBe("/api/v1/clients?limit=100");
    expect(headers.get("Authorization")).toBe("Bearer synthetic-access-token");
    expect(headers.get("X-Organization-ID")).toBe(session.organizationId);
    expect((init as RequestInit).cache).toBe("no-store");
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

  it("surfaces authorization failures without swallowing HTTP status", async () => {
    vi.stubGlobal("fetch", vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => response({ detail: "Organization access is not authorized." }, 403)));

    await expect(financeApi.listClients(session)).rejects.toMatchObject({
      name: "FinanceApiError",
      status: 403,
      message: "Organization access is not authorized."
    });
    expect(() => new FinanceApiError("denied", 403)).not.toThrow();
  });
});
