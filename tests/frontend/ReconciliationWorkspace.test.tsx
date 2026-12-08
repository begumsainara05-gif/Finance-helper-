import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ReconciliationWorkspace } from "../../src/components/ReconciliationWorkspace";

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
});
