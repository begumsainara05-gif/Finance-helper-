import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../../src/App";

function renderApp() {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
    ok: true,
    status: 200,
    json: async () => ({ status: "ok" })
  }));
  return render(<App />);
}

describe("Finance Helper workspace interactions", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });
  it("provides a skip link, named workspace navigation and current-page state", async () => {
    const user = userEvent.setup();
    renderApp();

    const skipLink = screen.getByRole("link", { name: "Skip to main content" });
    expect(skipLink).toHaveAttribute("href", "#workspace-content");
    expect(document.getElementById("workspace-content")).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Workspace navigation" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Overview" })).toHaveAttribute("aria-current", "page");

    await user.click(screen.getByRole("button", { name: "Reports" }));
    expect(screen.getByRole("button", { name: "Reports" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("button", { name: "Overview" })).not.toHaveAttribute("aria-current");
  });

  it("navigates to the selected section and closes the mobile menu", async () => {
    const user = userEvent.setup();
    renderApp();

    await user.click(screen.getByRole("button", { name: "Open navigation" }));
    expect(screen.getByRole("button", { name: "Close navigation" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Reports" }));

    expect(document.querySelector(".breadcrumb")).toHaveTextContent("Reports");
    expect(screen.queryByRole("button", { name: "Close navigation" })).not.toBeInTheDocument();
  });


  it("supports keyboard activation for navigation controls", async () => {
    const user = userEvent.setup();
    renderApp();
    const reportsButton = screen.getByRole("button", { name: "Reports" });
    reportsButton.focus();
    await user.keyboard("{Enter}");
    expect(document.querySelector(".breadcrumb")).toHaveTextContent("Reports");
  });

  it("composes client search with the status filter", async () => {
    const user = userEvent.setup();
    renderApp();
    await user.click(screen.getByRole("button", { name: "Clients" }));

    await user.type(screen.getByPlaceholderText("Search clients or GSTIN"), "northstar");
    await user.selectOptions(screen.getByRole("combobox", { name: "Filter clients by status" }), "Completed");

    expect(screen.getByText("Northstar Traders")).toBeInTheDocument();
    expect(screen.queryByText("Aarav Industries Pvt. Ltd.")).not.toBeInTheDocument();
    expect(screen.queryByText("Mehta Retail Group")).not.toBeInTheDocument();
  });

  it("toggles the demo safety notice with an accurately labelled control", async () => {
    const user = userEvent.setup();
    renderApp();

    expect(screen.getByText("You're exploring a demo workspace")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Hide safety notice" }));
    expect(screen.queryByText("You're exploring a demo workspace")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Show safety notice" }));
    expect(screen.getByText("You're exploring a demo workspace")).toBeInTheDocument();
  });

  it("updates only the selected exception and accepts a non-empty review note", async () => {
    const user = userEvent.setup();
    renderApp();
    await user.click(screen.getByRole("button", { name: /^Exceptions/ }));
    await user.click(screen.getByRole("button", { name: /EX-2048/ }));

    await user.selectOptions(screen.getByRole("combobox", { name: "Review status" }), "Resolved");
    await user.type(screen.getByPlaceholderText("Add a review note…"), "Checked against the source document.");
    await user.click(screen.getByRole("button", { name: "Add note" }));

    expect(screen.getByText("Checked against the source document.")).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Review status" })).toHaveValue("Resolved");
    expect(screen.getByText("EX-2047")).toBeInTheDocument();
  });

  it("supports keyboard-only exception note submission and labelled controls", async () => {
    const user = userEvent.setup();
    renderApp();
    await user.click(screen.getByRole("button", { name: /^Exceptions/ }));
    const status = screen.getByLabelText("Review status");
    const note = screen.getByPlaceholderText("Add a review note…");
    const addButton = screen.getByRole("button", { name: "Add note" });
    expect(status).toBeInTheDocument();
    expect(note).toBeInTheDocument();
    expect(addButton).toBeDisabled();

    await user.type(note, "Keyboard review note");
    expect(addButton).toBeEnabled();
    addButton.focus();
    await user.keyboard("{Enter}");
    expect(screen.getByText("Keyboard review note")).toBeInTheDocument();
    expect(note).toHaveValue("");
  });

  it("shows all settings groups and labels notification controls as preview-only", async () => {
    const user = userEvent.setup();
    renderApp();
    await user.click(screen.getByRole("button", { name: "Settings" }));

    expect(screen.getByRole("heading", { name: "Workspace details" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Display preferences" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Notifications" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Security & access" })).toBeInTheDocument();
    expect(screen.getByText(/Notification delivery is not connected in v0.1/)).toBeInTheDocument();
    expect(screen.getByText(/Connect an account to access protected organization workspaces/)).toBeInTheDocument();

    const reminders = screen.getByRole("switch", { name: "Exception reminders" });
    const summary = screen.getByRole("switch", { name: "Daily practice summary" });
    await user.click(reminders);
    await user.click(summary);
    expect(reminders).toHaveAttribute("aria-checked", "false");
    expect(summary).toHaveAttribute("aria-checked", "true");
  });

  it("updates a team assignment and preview preferences", async () => {
    const user = userEvent.setup();
    renderApp();
    await user.click(screen.getByRole("button", { name: "Team" }));
    await user.selectOptions(screen.getByRole("combobox", { name: "Assign EX-2048" }), "Priya Sharma");
    expect(screen.getByRole("combobox", { name: "Assign EX-2048" })).toHaveValue("Priya Sharma");

    await user.click(screen.getByRole("button", { name: "Settings" }));
    const compactToggle = screen.getByRole("switch", { name: "Compact table density" });
    expect(compactToggle).toHaveAttribute("aria-checked", "false");
    await user.click(compactToggle);
    expect(compactToggle).toHaveAttribute("aria-checked", "true");
  });

  it("restores device-local display and reminder preferences after a page reload", async () => {
    window.localStorage.clear();
    const user = userEvent.setup();
    const first = renderApp();
    await user.click(screen.getByRole("button", { name: "Settings" }));
    await user.click(screen.getByRole("switch", { name: "Compact table density" }));
    await user.click(screen.getByRole("switch", { name: "Exception reminders" }));
    await user.click(screen.getByRole("switch", { name: "Daily practice summary" }));

    expect(JSON.parse(window.localStorage.getItem("finance-helper:workspace-preferences:v1") || "{}")).toMatchObject({
      version: 1, compactDensity: true, exceptionAlerts: false, dailySummary: true
    });

    first.unmount();
    renderApp();
    await user.click(screen.getByRole("button", { name: "Settings" }));
    expect(screen.getByRole("switch", { name: "Compact table density" })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("switch", { name: "Exception reminders" })).toHaveAttribute("aria-checked", "false");
    expect(screen.getByRole("switch", { name: "Daily practice summary" })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByText(/Notification delivery is not connected in v0.1/)).toBeInTheDocument();
    expect(screen.getByText(/stored locally on this device only/)).toBeInTheDocument();
  });

  it("ignores malformed or outdated local preference data and uses safe defaults", async () => {
    window.localStorage.setItem("finance-helper:workspace-preferences:v1", "{not-json");
    renderApp();
    await userEvent.setup().click(screen.getByRole("button", { name: "Settings" }));
    expect(screen.getByRole("switch", { name: "Compact table density" })).toHaveAttribute("aria-checked", "false");
    expect(screen.getByRole("switch", { name: "Exception reminders" })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("switch", { name: "Daily practice summary" })).toHaveAttribute("aria-checked", "false");
  });

  it("keeps unavailable actions disabled instead of pretending they work", async () => {
    const user = userEvent.setup();
    renderApp();
    await user.click(screen.getByRole("button", { name: "Clients" }));
    expect(screen.getByRole("button", { name: /Add client/ })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Notifications unavailable in demo" })).toBeNull();
    expect(screen.getByTitle("Notifications are not included in v0.1.")).toBeInTheDocument();
    expect(screen.getByTitle("Use the workspace selector in the top bar to change organizations.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Current workspace/ })).toBeNull();
  });

  it("searches the exception queue and preserves review edits while navigating", async () => {
    const user = userEvent.setup();
    renderApp();
    await user.click(screen.getByRole("button", { name: /^Exceptions/ }));
    await user.type(screen.getByPlaceholderText("Search reference, client or invoice"), "MR/1198/26");
    expect(screen.getByRole("heading", { name: "EX-2047" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /EX-2048/ })).not.toBeInTheDocument();

    await user.clear(screen.getByPlaceholderText("Search reference, client or invoice"));
    await user.click(screen.getByRole("button", { name: /EX-2048/ }));
    await user.selectOptions(screen.getByLabelText("Review status"), "Resolved");
    await user.click(screen.getByRole("button", { name: "Team" }));
    await user.click(screen.getByRole("button", { name: /^Exceptions/ }));
    expect(screen.getByLabelText("Review status")).toHaveValue("Resolved");
  });

  it("exports a correctly encoded, formula-safe report CSV", async () => {
    const user = userEvent.setup();
    const fixture = {
      rules_version: "test-v1",
      gstr2b_count: 1,
      purchase_count: 1,
      result_count: 1,
      category_counts: { exact_match: 1 },
      results: [{
        category: "exact_match",
        match_key: { supplier_gstin: "18AABCA1234F1Z5", document_type: "invoice", invoice_number: "=1+1" },
        gstr2b_rows: [2],
        purchase_rows: [2],
        differences: [],
        explanation: "Synthetic test result."
      }],
      disclaimer: "Synthetic test result only."
    };
    const preview = (source_type: "gstr2b" | "purchase_register") => ({
      source_type, file_sha256: "a".repeat(64), valid_record_count: 1, invalid_record_count: 0,
      records: [{ supplier_gstin: "18AABCA1234F1Z5", recipient_gstin: "18AACCN5678G1Z2", document_type: "invoice", invoice_number: "INV-001", invoice_date: "2026-11-01", taxable_value: "1000.00", igst: "180.00", cgst: "0.00", sgst: "0.00", cess: "0.00", source_row: 2 }], preview: [], errors: [], errors_truncated: false, persisted: false
    });
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/health")) return { ok: true, status: 200, json: async () => ({ status: "ok" }) };
      if (url.includes("/imports/preview")) return { ok: true, status: 200, json: async () => preview(url.includes("source_type=gstr2b") ? "gstr2b" : "purchase_register") };
      if (url === "/api/v1/reconciliation/preview") return { ok: true, status: 200, json: async () => fixture };
      return { ok: false, status: 404, json: async () => ({ detail: "Unexpected request" }) };
    }));
    let exportedBlob: Blob | null = null;
    vi.stubGlobal("URL", {
      createObjectURL: vi.fn((blob: Blob) => { exportedBlob = blob; return "blob:finance-helper-report"; }),
      revokeObjectURL: vi.fn()
    });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const { container } = render(<App />);
    await user.click(screen.getByRole("button", { name: "Reconciliation" }));
    const inputs = container.querySelectorAll<HTMLInputElement>('input[type="file"]');
    await user.upload(inputs[0], new File(["synthetic"], "gstr2b.csv", { type: "text/csv" }));
    await user.upload(inputs[1], new File(["synthetic"], "purchase.csv", { type: "text/csv" }));
    await user.click(screen.getByRole("button", { name: /Validate & reconcile/ }));
    await screen.findByRole("heading", { name: "Reconciliation preview" });
    await user.click(screen.getByRole("button", { name: "Reports" }));
    await user.click(screen.getByRole("button", { name: "Export workpaper" }));

    expect(click).toHaveBeenCalledTimes(1);
    expect(click.mock.contexts[0]).toBeInstanceOf(HTMLAnchorElement);
    expect((click.mock.contexts[0] as HTMLAnchorElement).download).toBe("finance-helper-latest-reconciliation-workpaper.csv");
    expect(exportedBlob).not.toBeNull();
    const bytes = await new Promise<Uint8Array>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(new Uint8Array(reader.result as ArrayBuffer));
      reader.onerror = () => reject(reader.error);
      reader.readAsArrayBuffer(exportedBlob!);
    });
    expect(Array.from(bytes.slice(0, 3))).toEqual([239, 187, 191]);
    const csv = new TextDecoder().decode(bytes.slice(3));
    expect(csv).toContain("\r\n");
    expect(csv).toContain("'=1+1");
    expect(csv).not.toContain("\\\\r\\\\n");
  });

  it("allows the Practice overview reporting month to change using the current India calendar", async () => {
    const user = userEvent.setup();
    renderApp();
    const month = screen.getByRole("combobox", { name: "Practice overview month" });
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Kolkata",
      year: "numeric",
      month: "2-digit"
    }).formatToParts(new Date());
    const currentYear = Number(parts.find(part => part.type === "year")?.value);
    const currentMonth = Number(parts.find(part => part.type === "month")?.value);
    const previousMonthDate = new Date(Date.UTC(currentYear, currentMonth - 2, 1));
    const previousMonth = `${previousMonthDate.getUTCFullYear()}-${String(previousMonthDate.getUTCMonth() + 1).padStart(2, "0")}`;
    const currentMonthValue = `${currentYear}-${String(currentMonth).padStart(2, "0")}`;

    expect(month).toHaveValue(currentMonthValue);
    expect(month.querySelectorAll("option")).toHaveLength(48);
    await user.selectOptions(month, previousMonth);
    expect(month).toHaveValue(previousMonth);
    await user.selectOptions(month, currentMonthValue);
    expect(month).toHaveValue(currentMonthValue);
    expect(screen.getByText("Demo figures are illustrative; they are not filtered by month.")).toBeInTheDocument();
  });

  it("keeps the page heading, breadcrumb and quick actions synchronized with navigation", async () => {
    const user = userEvent.setup();
    renderApp();

    await user.click(screen.getByRole("button", { name: "Clients" }));
    expect(screen.getByRole("heading", { level: 1, name: "Clients" })).toBeInTheDocument();
    expect(document.querySelector(".breadcrumb")).toHaveTextContent("Workspace / Clients");
    expect(within(document.querySelector(".welcome-actions") as HTMLElement).getByRole("button", { name: "Overview" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "New reconciliation" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Reconciliation" }));
    expect(screen.getByRole("heading", { level: 1, name: "Reconciliation" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Start a reconciliation" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Validate & reconcile/ })).toBeDisabled();
    expect(document.querySelector(".breadcrumb")).toHaveTextContent("Workspace / Reconciliation");
    expect(screen.getByRole("button", { name: "View clients" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "View reports" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Reports" }));
    expect(screen.getByRole("heading", { level: 1, name: "Reports" })).toBeInTheDocument();
    expect(document.querySelector(".breadcrumb")).toHaveTextContent("Workspace / Reports");
    expect(screen.getByRole("button", { name: "View exceptions" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "New reconciliation" })).toBeInTheDocument();

    await user.click(within(document.querySelector(".sidebar") as HTMLElement).getByRole("button", { name: "Overview" }));
    await user.click(within(document.querySelector(".welcome-actions") as HTMLElement).getByRole("button", { name: "New reconciliation" }));
    expect(screen.getByRole("heading", { level: 1, name: "Reconciliation" })).toBeInTheDocument();
    expect(document.querySelector(".breadcrumb")).toHaveTextContent("Workspace / Reconciliation");
  });

  it("routes each overview metric card to its matching workspace section", async () => {
    const user = userEvent.setup();
    renderApp();

    await user.click(screen.getByRole("button", { name: /^Total clients:/ }));
    expect(screen.getByRole("heading", { level: 1, name: "Clients" })).toBeInTheDocument();

    await user.click(within(document.querySelector(".sidebar") as HTMLElement).getByRole("button", { name: "Overview" }));
    await user.click(screen.getByRole("button", { name: /^Invoices processed:/ }));
    expect(screen.getByRole("heading", { level: 1, name: "Reconciliation" })).toBeInTheDocument();

    await user.click(within(document.querySelector(".sidebar") as HTMLElement).getByRole("button", { name: "Overview" }));
    await user.click(screen.getByRole("button", { name: /^Exact matches:/ }));
    expect(screen.getByRole("heading", { level: 1, name: "Reconciliation" })).toBeInTheDocument();

    await user.click(within(document.querySelector(".sidebar") as HTMLElement).getByRole("button", { name: "Overview" }));
    await user.click(screen.getByRole("button", { name: /^Open exceptions:/ }));
    expect(screen.getByRole("heading", { level: 1, name: "Exceptions" })).toBeInTheDocument();
  });

});