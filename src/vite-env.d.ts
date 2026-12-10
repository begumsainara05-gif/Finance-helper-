/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly DEV: boolean;
  readonly VITE_FINANCE_HELPER_OIDC_ISSUER?: string;
  readonly VITE_FINANCE_HELPER_OIDC_CLIENT_ID?: string;
  readonly VITE_FINANCE_HELPER_OIDC_AUDIENCE?: string;
  readonly VITE_FINANCE_HELPER_OIDC_REDIRECT_URI?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
