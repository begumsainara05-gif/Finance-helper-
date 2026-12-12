import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FinanceAuthControls, FinanceAuthProvider, extractBearerAccessToken, validateOidcUrl, validateRedirectUri, useFinanceAuth } from "../../src/auth/FinanceAuthProvider";
import { FINANCE_SESSION_INVALID_EVENT } from "../../src/api/financeApi";

const STATE_KEY = "finance-helper.oauth.state";
const VERIFIER_KEY = "finance-helper.oauth.verifier";

function SessionHarness() {
  const { signOut } = useFinanceAuth();
  return <button type="button" onClick={signOut}>Test sign out</button>;
}

function renderAuth() {
  return render(
    <FinanceAuthProvider>
      <FinanceAuthControls />
      <SessionHarness />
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

  it("clears temporary PKCE material when an authenticated session is invalidated", () => {
    sessionStorage.setItem(STATE_KEY, "synthetic-state");
    sessionStorage.setItem(VERIFIER_KEY, "synthetic-verifier");
    renderAuth();

    act(() => {
      window.dispatchEvent(new Event(FINANCE_SESSION_INVALID_EVENT));
    });

    expect(sessionStorage.getItem(STATE_KEY)).toBeNull();
    expect(sessionStorage.getItem(VERIFIER_KEY)).toBeNull();
  });

  it("clears temporary PKCE material when the user signs out", () => {
    sessionStorage.setItem(STATE_KEY, "synthetic-state");
    sessionStorage.setItem(VERIFIER_KEY, "synthetic-verifier");
    renderAuth();

    act(() => {
      screen.getByRole("button", { name: "Test sign out" }).click();
    });

    expect(sessionStorage.getItem(STATE_KEY)).toBeNull();
    expect(sessionStorage.getItem(VERIFIER_KEY)).toBeNull();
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


describe("OIDC provider URL and token response validation", () => {
  it("accepts HTTPS issuer and endpoint URLs", () => {
    expect(validateOidcUrl("https://identity.example/tenant", false).protocol).toBe("https:");
    expect(validateOidcUrl("https://identity.example/oauth/token", false).hostname).toBe("identity.example");
  });

  it.each([
    "http://identity.example/.well-known/openid-configuration",
    "javascript:alert(1)",
    "https://user:password@identity.example/token",
    "https://identity.example/token#fragment",
    "not a URL"
  ])("rejects an unsafe or malformed provider URL: %s", value => {
    expect(() => validateOidcUrl(value, false)).toThrow();
  });

  it("allows HTTP only for explicitly local development endpoints", () => {
    expect(validateOidcUrl("http://localhost:9000/token", true).protocol).toBe("http:");
    expect(() => validateOidcUrl("http://identity.example/token", true)).toThrow();
    expect(() => validateOidcUrl("http://localhost:9000/token", false)).toThrow();
  });

  it("requires a non-empty bounded Bearer access token", () => {
    expect(extractBearerAccessToken({ access_token: "synthetic.jwt.value", token_type: "Bearer" })).toBe("synthetic.jwt.value");
    expect(extractBearerAccessToken({ access_token: "synthetic.jwt.value", token_type: "bearer" })).toBe("synthetic.jwt.value");
    expect(() => extractBearerAccessToken({ access_token: "token" })).toThrow();
    expect(() => extractBearerAccessToken({ access_token: "token", token_type: "MAC" })).toThrow();
    expect(() => extractBearerAccessToken({ access_token: "", token_type: "Bearer" })).toThrow();
    expect(() => extractBearerAccessToken({ access_token: "x".repeat(16 * 1024 + 1), token_type: "Bearer" })).toThrow();
    expect(() => extractBearerAccessToken(null)).toThrow();
  });
});

describe("OIDC redirect URI validation", () => {
  it("accepts a same-origin HTTPS callback path", () => {
    expect(validateRedirectUri("https://app.example.test/auth/callback", "https://app.example.test", false))
      .toBe("https://app.example.test/auth/callback");
  });

  it("rejects cross-origin and insecure callback destinations", () => {
    expect(() => validateRedirectUri("https://attacker.example/callback", "https://app.example.test", false)).toThrow();
    expect(() => validateRedirectUri("http://app.example.test/callback", "https://app.example.test", true)).toThrow();
  });

  it("rejects redirect URIs with credentials, query strings or fragments", () => {
    expect(() => validateRedirectUri("https://user:pass@app.example.test/callback", "https://app.example.test", false)).toThrow();
    expect(() => validateRedirectUri("https://app.example.test/callback?next=https://attacker.example", "https://app.example.test", false)).toThrow();
    expect(() => validateRedirectUri("https://app.example.test/callback#fragment", "https://app.example.test", false)).toThrow();
  });

  it("allows same-origin loopback callbacks only in development", () => {
    expect(validateRedirectUri("http://localhost:5173/callback", "http://localhost:5173", true))
      .toBe("http://localhost:5173/callback");
    expect(() => validateRedirectUri("http://localhost:5173/callback", "http://localhost:5173", false)).toThrow();
  });
});
