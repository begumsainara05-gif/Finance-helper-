import { describe, expect, it, vi } from "vitest";
import { financeApi } from "../../src/api/financeApi";
import { useFinanceAuth } from "../../src/auth/FinanceAuthProvider";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ReconciliationWorkspace } from "../../src/components/ReconciliationWorkspace";

vi.mock("../../src/auth/FinanceAuthProvider", () => ({
  useFinanceAuth: vi.fn(() => ({ accessToken: null, organizationId: "" }))
}));

const record = {
  supplier_gstin: "18AABCA1234F1Z5",
  recipient_gstin: "18AACCN5678G1Z2",
  document_type: "invoice",
  invoice_number: "INV-001",
  invoice_date: "2026-11-01",
  taxable_value: "1000.00",
  igst: "180.00",
  cgst: "0.00",
  sgst: "0.00",
  cess: "0.00",
  source_row: 2
};

function apiResponse(payload: unknown, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => payload };
}

function preview(source_type: "gstr2b" | "purchase_register") {
  return {
    source_type,
    file_sha256: "a".repeat(64),
    valid_record_count: 1,
    invalid_record_count: 0,
    records: [record],
    preview: [record],
    errors: [],
    errors_truncated: false,
    persisted: false
  };
}

const result = {
  rules_version: "test-v1",
  gstr2b_count: 1,
  purchase_count: 1,
  result_count: 1,
  category_counts: { exact_match: 1 },
  results: [{
    category: "exact_match",
    match_key: { supplier_gstin: record.supplier_gstin, document_type: "invoice", invoice_number: "INV-001" },
    gstr2b_rows: [2],
    purchase_rows: [2],
    differences: [],
    explanation: "All compared fields match."
  }],
  disclaimer: "Synthetic test result only."
};

describe("ReconciliationWorkspace interactions", () => {
  it("requires both files, validates them, reconciles and reports the latest result", async () => {
    const user = userEvent.setup();
    const onResult = vi.fn();
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/health")) return apiResponse({ status: "ok" });
      if (url.includes("/imports/preview")) {
        return apiResponse(preview(url.includes("source_type=gstr2b") ? "gstr2b" : "purchase_register"));
      }
      if (url === "/api/v1/reconciliation/preview") return apiResponse(result);
      return apiResponse({ detail: "Unexpected request" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const { container } = render(<ReconciliationWorkspace onResult={onResult} />);
    const runButton = screen.getByRole("button", { name: /Validate & reconcile/ });
    expect(runButton).toBeDisabled();

    const fileInputs = container.querySelectorAll<HTMLInputElement>('input[type="file"]');
    await user.upload(fileInputs[0], new File(["synthetic gstr2b"], "gstr2b.csv", { type: "text/csv" }));
    expect(runButton).toBeDisabled();
    await user.upload(fileInputs[1], new File(["synthetic purchase"], "purchase.csv", { type: "text/csv" }));
    expect(runButton).toBeEnabled();

    await user.click(runButton);
    expect(await screen.findByRole("heading", { name: "Reconciliation preview" })).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(4);
    expect(onResult).toHaveBeenLastCalledWith(result);
    expect(screen.getByText("All compared fields match.")).toBeInTheDocument();
  });

  it("shows API validation errors and does not call reconciliation", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/health")) return apiResponse({ status: "ok" });
      if (url.includes("/imports/preview")) return apiResponse({ detail: "CSV validation failed." }, 422);
      return apiResponse({ detail: "Unexpected request" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const { container } = render(<ReconciliationWorkspace onResult={vi.fn()} />);
    const fileInputs = container.querySelectorAll<HTMLInputElement>('input[type="file"]');
    await user.upload(fileInputs[0], new File(["bad"], "gstr2b.csv", { type: "text/csv" }));
    await user.upload(fileInputs[1], new File(["bad"], "purchase.csv", { type: "text/csv" }));
    await user.click(screen.getByRole("button", { name: /Validate & reconcile/ }));

    expect(await screen.findByRole("alert")).toHaveTextContent("CSV validation failed.");
    expect(fetchMock.mock.calls.some(([url]) => String(url) === "/api/v1/reconciliation/preview")).toBe(false);
  });

  it("clears selected files and result state", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/health")) return apiResponse({ status: "ok" });
      if (url.includes("/imports/preview")) {
        return apiResponse(preview(url.includes("source_type=gstr2b") ? "gstr2b" : "purchase_register"));
      }
      if (url === "/api/v1/reconciliation/preview") return apiResponse(result);
      return apiResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const { container } = render(<ReconciliationWorkspace onResult={vi.fn()} />);
    const fileInputs = container.querySelectorAll<HTMLInputElement>('input[type="file"]');
    await user.upload(fileInputs[0], new File(["gstr"], "gstr2b.csv", { type: "text/csv" }));
    await user.upload(fileInputs[1], new File(["purchase"], "purchase.csv", { type: "text/csv" }));
    await user.click(screen.getByRole("button", { name: /Validate & reconcile/ }));
    await screen.findByRole("heading", { name: "Reconciliation preview" });

    await user.click(screen.getByRole("button", { name: "Clear" }));
    await waitFor(() => expect(screen.queryByRole("heading", { name: "Reconciliation preview" })).not.toBeInTheDocument());
    expect(fileInputs[0].files).toHaveLength(0);
    expect(fileInputs[1].files).toHaveLength(0);
    expect(screen.getByRole("button", { name: /Validate & reconcile/ })).toBeDisabled();
  });

  it("paginates reconciliation results and returns to the first page", async () => {
    const user = userEvent.setup();
    const manyResults = {
      ...result,
      result_count: 30,
      category_counts: { partial_match: 30 },
      results: Array.from({ length: 30 }, (_, index) => ({
        ...result.results[0],
        category: "partial_match",
        match_key: { ...result.results[0].match_key, invoice_number: `INV-${String(index + 1).padStart(3, "0")}` },
        explanation: `Synthetic row ${index + 1}`
      }))
    };
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/health")) return apiResponse({ status: "ok" });
      if (url.includes("/imports/preview")) return apiResponse(preview(url.includes("source_type=gstr2b") ? "gstr2b" : "purchase_register"));
      if (url === "/api/v1/reconciliation/preview") return apiResponse(manyResults);
      return apiResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);
    const { container } = render(<ReconciliationWorkspace onResult={vi.fn()} />);
    const inputs = container.querySelectorAll<HTMLInputElement>('input[type="file"]');
    await user.upload(inputs[0], new File(["gstr"], "gstr.csv", { type: "text/csv" }));
    await user.upload(inputs[1], new File(["purchase"], "purchase.csv", { type: "text/csv" }));
    await user.click(screen.getByRole("button", { name: /Validate & reconcile/ }));
    await screen.findByText("Showing 1–25 of 30 classifications");
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText("Showing 26–30 of 30 classifications")).toBeInTheDocument();
    expect(screen.getByText("INV-030")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Previous" }));
    expect(screen.getByText("Showing 1–25 of 30 classifications")).toBeInTheDocument();
    expect(screen.getAllByText("INV-001").length).toBeGreaterThan(0);
  });

  it("invalidates both previews and the prior result when either source file changes", async () => {
    const user = userEvent.setup();
    const onResult = vi.fn();
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/health")) return apiResponse({ status: "ok" });
      if (url.includes("/imports/preview")) return apiResponse(preview(url.includes("source_type=gstr2b") ? "gstr2b" : "purchase_register"));
      if (url === "/api/v1/reconciliation/preview") return apiResponse(result);
      return apiResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);
    const { container } = render(<ReconciliationWorkspace onResult={onResult} />);
    const inputs = container.querySelectorAll<HTMLInputElement>('input[type="file"]');
    await user.upload(inputs[0], new File(["gstr"], "gstr.csv", { type: "text/csv" }));
    await user.upload(inputs[1], new File(["purchase"], "purchase.csv", { type: "text/csv" }));
    await user.click(screen.getByRole("button", { name: /Validate & reconcile/ }));
    await screen.findByRole("heading", { name: "Reconciliation preview" });
    await user.upload(inputs[0], new File(["replacement"], "replacement.csv", { type: "text/csv" }));

    expect(screen.queryByRole("heading", { name: "Reconciliation preview" })).not.toBeInTheDocument();
    expect(screen.queryByText(/SHA-256:/)).not.toBeInTheDocument();
    expect(onResult).toHaveBeenLastCalledWith(null);
    expect(screen.getByRole("button", { name: /Validate & reconcile/ })).toBeEnabled();
  });

  it("downloads the standard template and both named synthetic CSV samples", async () => {
    const user = userEvent.setup();
    const blobs: Blob[] = [];
    vi.stubGlobal("fetch", vi.fn(async () => apiResponse({ status: "ok" })));
    vi.stubGlobal("URL", {
      createObjectURL: vi.fn((blob: Blob) => {
        blobs.push(blob);
        return `blob:finance-helper-sample-${blobs.length}`;
      }),
      revokeObjectURL: vi.fn()
    });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    render(<ReconciliationWorkspace onResult={vi.fn()} />);

    await user.click(screen.getByRole("button", { name: /CSV template/ }));
    await user.click(screen.getByRole("button", { name: /Sample GSTR-2B/ }));
    await user.click(screen.getByRole("button", { name: /Sample purchase register/ }));

    expect(click).toHaveBeenCalledTimes(3);
    expect(click.mock.contexts.map(anchor => (anchor as HTMLAnchorElement).download)).toEqual([
      "finance-helper-standard-template.csv",
      "finance-helper-synthetic-gstr2b.csv",
      "finance-helper-synthetic-purchase-register.csv"
    ]);
    const readText = (blob: Blob) => new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.onerror = () => reject(reader.error);
      reader.readAsText(blob);
    });
    const contents = await Promise.all(blobs.map(readText));
    expect(contents[0]).toContain("supplier_gstin,recipient_gstin,document_type");
    expect(contents[1]).toContain("INV-001");
    expect(contents[1]).toContain("DUP-100");
    expect(contents[2]).toContain("INV-004");
  });

  it("rejects empty, oversized and non-CSV files before any API upload", async () => {
    const user = userEvent.setup({ applyAccept: false });
    const fetchMock = vi.fn(async () => apiResponse({ status: "ok" }));
    vi.stubGlobal("fetch", fetchMock);
    const { container } = render(<ReconciliationWorkspace onResult={vi.fn()} />);
    const inputs = container.querySelectorAll<HTMLInputElement>('input[type="file"]');
    await user.upload(inputs[0], new File([], "empty.csv", { type: "text/csv" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("selected CSV file is empty");
    expect(screen.getByRole("button", { name: /Validate & reconcile/ })).toBeDisabled();

    await user.upload(inputs[0], new File(["x".repeat(4 * 1024 * 1024 + 1)], "too-large.csv", { type: "text/csv" }));
    expect(screen.getByRole("alert")).toHaveTextContent("exceeds the 4 MiB file limit");

    fireEvent.change(inputs[0], { target: { files: [new File(["not csv"], "notes.txt", { type: "text/plain" })] } });
    expect(screen.getByRole("alert")).toHaveTextContent(".csv extension");
    expect(fetchMock.mock.calls.length).toBe(1);
  });

  it("shows the manual-review reason beside a partial match", async () => {
    const user = userEvent.setup();
    const partialResult = {
      ...result,
      category_counts: { partial_match: 1 },
      results: [{
        ...result.results[0],
        category: "partial_match",
        rule_id: "exact-key-field-differences-v1",
        requires_manual_review: true,
        review_reason: "Taxable value differs; verify the source documents.",
        differences: [{ field: "taxable_value", gstr2b_value: "1000.00", purchase_value: "1050.00" }]
      }]
    };
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/health")) return apiResponse({ status: "ok" });
      if (url.includes("/imports/preview")) return apiResponse(preview(url.includes("source_type=gstr2b") ? "gstr2b" : "purchase_register"));
      if (url === "/api/v1/reconciliation/preview") return apiResponse(partialResult);
      return apiResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const { container } = render(<ReconciliationWorkspace onResult={vi.fn()} />);
    const inputs = container.querySelectorAll<HTMLInputElement>('input[type="file"]');
    await user.upload(inputs[0], new File(["gstr"], "gstr.csv", { type: "text/csv" }));
    await user.upload(inputs[1], new File(["purchase"], "purchase.csv", { type: "text/csv" }));
    await user.click(screen.getByRole("button", { name: /Validate & reconcile/ }));

    expect(await screen.findByText("exact-key-field-differences-v1")).toBeInTheDocument();
    expect(screen.getByText("Taxable value differs; verify the source documents.")).toBeInTheDocument();
  });


});

});