import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { financeApi, FINANCE_SESSION_INVALID_EVENT, type ApiOrganization } from "../api/financeApi";

export type FinanceSession = {
  accessToken: string;
  organizationId: string;
};

type FinanceAuthContextValue = {
  accessToken: string | null;
  organizationId: string;
  organizations: ApiOrganization[];
  setOrganizationId: (value: string) => void;
  configured: boolean;
  busy: boolean;
  error: string;
  signIn: () => Promise<void>;
  signOut: () => Promise<void>;
};

const FinanceAuthContext = createContext<FinanceAuthContextValue | null>(null);
const ISSUER = import.meta.env.VITE_FINANCE_HELPER_OIDC_ISSUER || "";
const CLIENT_ID = import.meta.env.VITE_FINANCE_HELPER_OIDC_CLIENT_ID || "";
const API_AUDIENCE = import.meta.env.VITE_FINANCE_HELPER_OIDC_AUDIENCE || "";
const REDIRECT_URI = import.meta.env.VITE_FINANCE_HELPER_OIDC_REDIRECT_URI || window.location.origin;
const STATE_KEY = "finance-helper.oauth.state";
const VERIFIER_KEY = "finance-helper.oauth.verifier";

function base64Url(bytes: Uint8Array): string {
  let binary = "";
  bytes.forEach(value => { binary += String.fromCharCode(value); });
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function randomValue(size = 32): string {
  const bytes = new Uint8Array(size);
  crypto.getRandomValues(bytes);
  return base64Url(bytes);
}

export function validateOidcUrl(value: string, allowLocalHttp: boolean): URL {
  let parsed: URL;
  try {
    parsed = new URL(value);
  } catch {
    throw new Error("The identity provider metadata contains an invalid URL.");
  }
  const localDevelopment = allowLocalHttp
    && ["localhost", "127.0.0.1", "[::1]"].includes(parsed.hostname);
  if (
    !parsed.hostname
    || parsed.username
    || parsed.password
    || parsed.hash
    || (parsed.protocol !== "https:" && !(parsed.protocol === "http:" && localDevelopment))
  ) {
    throw new Error("The identity provider must use a valid HTTPS URL.");
  }
  return parsed;
}

export function validateRedirectUri(value: string, currentOrigin: string, allowLocalHttp: boolean): string {
  const parsed = validateOidcUrl(value, allowLocalHttp);
  let expectedOrigin: string;
  try {
    expectedOrigin = new URL(currentOrigin).origin;
  } catch {
    throw new Error("The application origin is invalid.");
  }
  if (parsed.origin !== expectedOrigin || parsed.search || parsed.hash) {
    throw new Error("The sign-in redirect URI must be a same-origin URL without query or fragment.");
  }
  return parsed.toString();
}
export function extractBearerAccessToken(tokenPayload: unknown): string {
  if (!tokenPayload || typeof tokenPayload !== "object" || Array.isArray(tokenPayload)) {
    throw new Error("The identity provider returned an invalid token response.");
  }
  const payload = tokenPayload as Record<string, unknown>;
  if (
    typeof payload.access_token !== "string"
    || !payload.access_token
    || payload.access_token.length > 16 * 1024
    || typeof payload.token_type !== "string"
    || payload.token_type.toLowerCase() !== "bearer"
  ) {
    throw new Error("The identity provider returned an invalid token response.");
  }
  return payload.access_token;
}

async function discover(): Promise<{ authorization_endpoint: string; token_endpoint: string }> {
  if (!ISSUER || !CLIENT_ID) throw new Error("OIDC sign-in is not configured for this environment.");
  const issuerUrl = validateOidcUrl(ISSUER, import.meta.env.DEV);
  if (issuerUrl.search) throw new Error("The configured identity issuer URL must not contain a query string.");
  const response = await fetch(`${ISSUER.endsWith("/") ? ISSUER.slice(0, -1) : ISSUER}/.well-known/openid-configuration`, { headers: { Accept: "application/json" }, redirect: "error" });
  if (!response.ok) throw new Error("The identity provider discovery request failed.");
  const metadata = await response.json();
  if (metadata.issuer !== ISSUER || typeof metadata.authorization_endpoint !== "string" || typeof metadata.token_endpoint !== "string") {
    throw new Error("The identity provider metadata did not match the configured issuer.");
  }
  for (const endpoint of [metadata.authorization_endpoint, metadata.token_endpoint]) {
    validateOidcUrl(endpoint, import.meta.env.DEV);
  }
  return metadata;
}

async function readJson(response: Response): Promise<any> {
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof payload?.detail === "string" ? payload.detail : "The request could not be completed.";
    throw new Error(detail);
  }
  return payload;
}

export function FinanceAuthProvider({ children }: { children: ReactNode }) {
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [organizationId, setOrganizationId] = useState("");
  const [organizations, setOrganizations] = useState<ApiOrganization[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const callbackStarted = useRef(false);
  const configured = Boolean(ISSUER && CLIENT_ID);

  useEffect(() => {
    const handleInvalidSession = () => {
      sessionStorage.removeItem(STATE_KEY);
      sessionStorage.removeItem(VERIFIER_KEY);
      setAccessToken(null);
      setOrganizationId("");
      setOrganizations([]);
      setError("Your session expired or is no longer valid. Please sign in again.");
    };
    window.addEventListener(FINANCE_SESSION_INVALID_EVENT, handleInvalidSession);
    return () => window.removeEventListener(FINANCE_SESSION_INVALID_EVENT, handleInvalidSession);
  }, []);

  useEffect(() => {
    if (callbackStarted.current) return;
    const params = new URLSearchParams(window.location.search);
    const code = params.get("code");
    const oauthError = params.get("error");
    if (oauthError) {
      callbackStarted.current = true;
      sessionStorage.removeItem(STATE_KEY);
      sessionStorage.removeItem(VERIFIER_KEY);
      setError("The identity provider cancelled or rejected sign-in.");
      window.history.replaceState({}, document.title, window.location.pathname);
      return;
    }
    if (!code) return;
    callbackStarted.current = true;
    const state = params.get("state") || "";
    const expectedState = sessionStorage.getItem(STATE_KEY) || "";
    const verifier = sessionStorage.getItem(VERIFIER_KEY) || "";
    sessionStorage.removeItem(STATE_KEY);
    sessionStorage.removeItem(VERIFIER_KEY);
    window.history.replaceState({}, document.title, window.location.pathname);
    const callbackIssuer = params.get("iss");
    if (
      !code || code.length > 4096
      || !state || state.length > 128
      || !expectedState || state !== expectedState
      || !/^[A-Za-z0-9_-]{64}$/.test(verifier)
      || (callbackIssuer && callbackIssuer !== ISSUER)
    ) {
      setError("Sign-in could not be verified. Please start again.");
      return;
    }

    let active = true;
    setBusy(true);
    void (async () => {
      try {
        const metadata = await discover();
        const response = await fetch(metadata.token_endpoint, {
          method: "POST",
          headers: { "Content-Type": "application/x-www-form-urlencoded", Accept: "application/json" },
          body: new URLSearchParams({
            grant_type: "authorization_code",
            client_id: CLIENT_ID,
            code,
            redirect_uri: validateRedirectUri(REDIRECT_URI, window.location.origin, import.meta.env.DEV),
            code_verifier: verifier
          }),
          redirect: "error"
        });
        const tokenPayload = await readJson(response);
        const accessToken = extractBearerAccessToken(tokenPayload);
        const verify = await fetch("/api/v1/auth/session", {
          headers: { Authorization: `Bearer ${accessToken}` }
        });
        await readJson(verify);
        if (active) {
          const organizationResult = await financeApi.listOrganizations(accessToken);
          setAccessToken(accessToken);
          setOrganizations(organizationResult.items);
          setOrganizationId(organizationResult.items.length === 1 ? organizationResult.items[0].id : "");
          setError(organizationResult.items.length === 0 ? "No active organization membership is linked to this account." : "");
        }
      } catch (caught) {
        if (active) setError(caught instanceof Error ? caught.message : "Sign-in failed.");
      } finally {
        if (active) setBusy(false);
      }
    })();
    return () => { active = false; };
  }, []);

  const signIn = async () => {
    setError("");
    setBusy(true);
    try {
      const metadata = await discover();
      const redirectUri = validateRedirectUri(REDIRECT_URI, window.location.origin, import.meta.env.DEV);
      const verifier = randomValue(48);
      const challenge = base64Url(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier))));
      const state = randomValue(32);
      sessionStorage.setItem(STATE_KEY, state);
      sessionStorage.setItem(VERIFIER_KEY, verifier);
      const url = new URL(metadata.authorization_endpoint);
      const authorizationParams = new URLSearchParams({
        response_type: "code",
        client_id: CLIENT_ID,
        redirect_uri: redirectUri,
        scope: "openid",
        state,
        code_challenge: challenge,
        code_challenge_method: "S256"
      });
      if (API_AUDIENCE) authorizationParams.set("audience", API_AUDIENCE);
      url.search = authorizationParams.toString();
      window.location.assign(url.toString());
    } catch (caught) {
      sessionStorage.removeItem(STATE_KEY);
      sessionStorage.removeItem(VERIFIER_KEY);
      setError(caught instanceof Error ? caught.message : "Could not start sign-in.");
      setBusy(false);
    }
  };

  const signOut = async () => {
    const currentToken = accessToken;
    sessionStorage.removeItem(STATE_KEY);
    sessionStorage.removeItem(VERIFIER_KEY);
    setAccessToken(null);
    setOrganizationId("");
    setOrganizations([]);
    setError("");
    if (currentToken) {
      try {
        const response = await fetch("/api/v1/auth/logout", {
          method: "POST",
          headers: { Authorization: `Bearer ${currentToken}` }
        });
        if (!response.ok) {
          setError("Signed out locally, but server revocation could not be confirmed.");
        }
      } catch {
        setError("Signed out locally, but server revocation could not be confirmed.");
      }
    }
  };

  const value = useMemo(() => ({
    accessToken, organizationId, organizations, setOrganizationId, configured, busy, error, signIn, signOut
  }), [accessToken, organizationId, organizations, configured, busy, error]);

  return <FinanceAuthContext.Provider value={value}>{children}</FinanceAuthContext.Provider>;
}

const EMPTY_AUTH_CONTEXT: FinanceAuthContextValue = {
  accessToken: null,
  organizationId: "",
  organizations: [],
  setOrganizationId: () => {},
  configured: Boolean(ISSUER && CLIENT_ID),
  busy: false,
  error: "",
  signIn: async () => {},
  signOut: async () => {}
};

export function useFinanceAuth(): FinanceAuthContextValue {
  return useContext(FinanceAuthContext) || EMPTY_AUTH_CONTEXT;
}

export function FinanceAuthControls() {
  const { accessToken, organizationId, organizations, setOrganizationId, configured, busy, error, signIn, signOut } = useFinanceAuth();
  return <div className="auth-controls">
    {accessToken ? <>
      <span className="auth-connected"><i/> Authenticated session</span>
      <label className="org-id-control">
        <span>Workspace</span>
        <select aria-label="Organization workspace" value={organizationId} onChange={event => setOrganizationId(event.target.value)} disabled={organizations.length === 0}>
          <option value="">{organizations.length ? "Select organization" : "No active organization"}</option>
          {organizations.map(organization => <option key={organization.id} value={organization.id}>{organization.name} · {organization.role}</option>)}
        </select>
      </label>
      <button className="button button-secondary auth-button" type="button" onClick={signOut}>Sign out</button>
    </> : <button className="button button-secondary auth-button" type="button" onClick={() => void signIn()} disabled={!configured || busy}>
      {busy ? "Connecting…" : configured ? "Connect account" : "Sign-in not configured"}
    </button>}
    {error && <span className="auth-error" role="alert">{error}</span>}
  </div>;
}
