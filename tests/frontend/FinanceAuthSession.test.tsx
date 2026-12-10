import { act, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FinanceAuthControls, FinanceAuthProvider } from "../../src/auth/FinanceAuthProvider";
import { FINANCE_SESSION_INVALID_EVENT } from "../../src/api/financeApi";

describe("Finance Helper session invalidation", () => {
  it("clears the local session and asks the user to authenticate again", () => {
    render(
      <FinanceAuthProvider>
        <FinanceAuthControls />
      </FinanceAuthProvider>
    );

    act(() => {
      window.dispatchEvent(new Event(FINANCE_SESSION_INVALID_EVENT));
    });

    expect(screen.getByRole("alert").textContent).toContain(
      "Your session expired or is no longer valid. Please sign in again."
    );
    expect(screen.getByRole("button", { name: "Sign-in not configured" })).toBeTruthy();
  });
});
