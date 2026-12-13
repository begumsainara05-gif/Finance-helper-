export type WorkspacePreferences = {
  compactDensity: boolean;
  exceptionAlerts: boolean;
  dailySummary: boolean;
};

export const DEFAULT_WORKSPACE_PREFERENCES: WorkspacePreferences = {
  compactDensity: false,
  exceptionAlerts: true,
  dailySummary: false,
};

const STORAGE_KEY = "finance-helper:workspace-preferences:v1";
const STORAGE_VERSION = 1;

function browserStorage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

/** Read only non-sensitive, device-local presentation/reminder preferences. */
export function loadWorkspacePreferences(): WorkspacePreferences {
  try {
    const storage = browserStorage();
    const raw = storage?.getItem(STORAGE_KEY);
    if (!raw) return { ...DEFAULT_WORKSPACE_PREFERENCES };

    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") return { ...DEFAULT_WORKSPACE_PREFERENCES };

    const value = parsed as Record<string, unknown>;
    if (value.version !== STORAGE_VERSION) return { ...DEFAULT_WORKSPACE_PREFERENCES };

    return {
      compactDensity: typeof value.compactDensity === "boolean"
        ? value.compactDensity
        : DEFAULT_WORKSPACE_PREFERENCES.compactDensity,
      exceptionAlerts: typeof value.exceptionAlerts === "boolean"
        ? value.exceptionAlerts
        : DEFAULT_WORKSPACE_PREFERENCES.exceptionAlerts,
      dailySummary: typeof value.dailySummary === "boolean"
        ? value.dailySummary
        : DEFAULT_WORKSPACE_PREFERENCES.dailySummary,
    };
  } catch {
    // Disabled storage, malformed JSON and private-mode failures must not break
    // the workspace; the UI simply falls back to safe defaults.
    return { ...DEFAULT_WORKSPACE_PREFERENCES };
  }
}

/** Persist preferences locally; never store identity, client or financial data. */
export function saveWorkspacePreferences(preferences: WorkspacePreferences): boolean {
  try {
    const storage = browserStorage();
    if (!storage) return false;
    storage.setItem(STORAGE_KEY, JSON.stringify({
      version: STORAGE_VERSION,
      compactDensity: preferences.compactDensity,
      exceptionAlerts: preferences.exceptionAlerts,
      dailySummary: preferences.dailySummary,
    }));
    return true;
  } catch {
    return false;
  }
}
