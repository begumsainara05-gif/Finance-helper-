import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FinanceAuthControls, FinanceAuthProvider } from "../../src/auth/FinanceAuthProvider";
import { FINANCE_SESSION_INVALID_EVENT } from "../../src/api/financeApi";

const STATE_KEY = "finance-helper.oauth.state";
const VERIFIER_KEY = "finance-helper.oauth.verifier";

function renderAuth() {
  return render(
    <FinanceAuthProvider>
      <FinanceAuthControls />
    </FinanceAuthProvider>
  );
}

describe("Finance Helper browser session and OIDC callback handling", () => {
  beforeEach(() => {
    sessionStorage.clear();
    window.history.replaceState({}, document.title, "/");
  });

  afterEach(() => {
    cleanup();
    sessionStorage.clear();
    window.history.replaceState({}, document.title, "/");
  });

  it("shows a re-authentication prompt after session invalidation", () => {
    renderAuth();

    act(() => {
      window.dispatchEvent(new Event(FINANCE_SESSION_INVALID_EVENT));
    });

    expect(screen.getByRole("alert").textContent).toContain(
      "Your session expired or is no longer valid. Please sign in again."
    );
    expect(screen.getByRole("button", { name: "Sign-in not configured" })).toBeTruthy();
  });

  it("clears temporary PKCE material when the identity provider returns an OAuth error", () => {
    sessionStorage.setItem(STATE_KEY, "synthetic-state");
    sessionStorage.setItem(VERIFIER_KEY, "synthetic-verifier");
    window.history.replaceState({}, document.title, "/?error=access_denied&state=synthetic-state");

    renderAuth();

    expect(screen.getByRole("alert").textContent).toContain(
      "The identity provider cancelled or rejected sign-in."
    );
    expect(sessionStorage.getItem(STATE_KEY)).toBeNull();
    expect(sessionStorage.getItem(VERIFIER_KEY)).toBeNull();
    expect(window.location.search).toBe("");
  });

  it("rejects a callback with a mismatched state and removes temporary PKCE material", () => {
    sessionStorage.setItem(STATE_KEY, "expected-state");
    sessionStorage.setItem(VERIFIER_KEY, "synthetic-verifier");
    window.history.replaceState({}, document.title, "/?code=synthetic-code&state=attacker-state");

    renderAuth();

    expect(screen.getByRole("alert").textContent).toContain(
      "Sign-in could not be verified. Please start again."
    );
    expect(sessionStorage.getItem(STATE_KEY)).toBeNull();
    expect(sessionStorage.getItem(VERIFIER_KEY)).toBeNull();
    expect(window.location.search).toBe("");
  });

  it("rejects a callback when the PKCE verifier is missing", () => {
    sessionStorage.setItem(STATE_KEY, "expected-state");
    window.history.replaceState({}, document.title, "/?code=synthetic-code&state=expected-state");

    renderAuth();

    expect(screen.getByRole("alert").textContent).toContain(
      "Sign-in could not be verified. Please start again."
    );
    expect(sessionStorage.getItem(STATE_KEY)).toBeNull();
    expect(window.location.search).toBe("");
  });

  it("does not start a token exchange when callback state validation fails", () => {
    sessionStorage.setItem(STATE_KEY, "expected-state");
    sessionStorage.setItem(VERIFIER_KEY, "synthetic-verifier");
    window.history.replaceState({}, document.title, "/?code=synthetic-code&state=wrong-state");
    const fetchSpy = vi.spyOn(globalThis, "fetch");

    renderAuth();

    expect(fetchSpy).not.toHaveBeenCalled();
    fetchSpy.mockRestore();
  });
});
