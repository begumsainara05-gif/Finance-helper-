import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { financeApi } from "../../src/api/financeApi";
import { PersistentTeamWorkspace } from "../../src/components/PersistentTeamWorkspace";

const session = {
  accessToken: "synthetic-access-token",
  organizationId: "a1000000-0000-4000-8000-000000000001"
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("persistent organization team directory", () => {
  it("loads verified directory members for an owner/admin workspace", async () => {
    const request = vi.spyOn(financeApi, "listOrganizationMembers").mockResolvedValue({
      items: [{
        user_id: "a2000000-0000-4000-8000-000000000002",
        role: "reviewer",
        label: "Reviewer · 000002"
      }]
    });

    render(<PersistentTeamWorkspace session={session} canView/>);

    expect(await screen.findByText("Reviewer · 000002")).toBeTruthy();
    expect(screen.getByText("Verified directory")).toBeTruthy();
    expect(request).toHaveBeenCalledWith(session.accessToken, session.organizationId);
  });

  it("does not call the directory endpoint for a non-owner/admin role", () => {
    const request = vi.spyOn(financeApi, "listOrganizationMembers");

    render(<PersistentTeamWorkspace session={session} canView={false}/>);

    expect(screen.getByText("Team directory access is restricted")).toBeTruthy();
    expect(request).not.toHaveBeenCalled();
  });

  it("shows an API failure without falling back to sample members", async () => {
    vi.spyOn(financeApi, "listOrganizationMembers").mockRejectedValue(new Error("Organization access is not authorized."));

    render(<PersistentTeamWorkspace session={session} canView/>);

    expect(await screen.findByRole("alert")).toHaveTextContent("Organization access is not authorized.");
    await waitFor(() => expect(screen.queryByText("Priya Sharma")).toBeNull());
  });
});
