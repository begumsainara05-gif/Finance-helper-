import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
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

  it("keeps unavailable actions disabled instead of pretending they work", async () => {
    const user = userEvent.setup();
    renderApp();
    await user.click(screen.getByRole("button", { name: "Clients" }));
    expect(screen.getByRole("button", { name: /Add client/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Notifications unavailable in demo" })).toBeDisabled();
    expect(screen.getByTitle("Workspace switching requires authenticated organization access.")).toBeDisabled();
  });
});
