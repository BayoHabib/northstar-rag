export interface ClientRuntimeSettings {
  apiBase: string;
  apiKey: string;
  tenantId: string;
  projectId: string;
  sessionId: string;
}

const STORAGE_KEYS = {
  apiBase: "rag.ui.apiBase",
  apiKey: "rag.ui.apiKey",
  tenantId: "rag.ui.tenantId",
  projectId: "rag.ui.projectId",
  sessionId: "rag.ui.sessionId",
} as const;

const ENV_DEFAULTS: ClientRuntimeSettings = {
  apiBase: process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000",
  apiKey: process.env.NEXT_PUBLIC_API_KEY || "",
  tenantId: process.env.NEXT_PUBLIC_TENANT_ID || "",
  projectId: process.env.NEXT_PUBLIC_PROJECT_ID || "",
  sessionId: "",
};

function readStoredValue(key: string): string {
  if (typeof window === "undefined") {
    return "";
  }

  try {
    return window.localStorage.getItem(key) || "";
  } catch {
    return "";
  }
}

function writeStoredValue(key: string, value: string): void {
  if (typeof window === "undefined") {
    return;
  }

  try {
    if (value.trim()) {
      window.localStorage.setItem(key, value);
    } else {
      window.localStorage.removeItem(key);
    }
  } catch {
    // Ignore storage failures in private browsing / blocked storage modes.
  }
}

export function createSessionId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `session-${crypto.randomUUID()}`;
  }

  return `session-${Math.random().toString(36).slice(2, 12)}`;
}

export function readClientRuntimeSettings(): ClientRuntimeSettings {
  return {
    apiBase: readStoredValue(STORAGE_KEYS.apiBase) || ENV_DEFAULTS.apiBase,
    apiKey: readStoredValue(STORAGE_KEYS.apiKey) || ENV_DEFAULTS.apiKey,
    tenantId: readStoredValue(STORAGE_KEYS.tenantId) || ENV_DEFAULTS.tenantId,
    projectId: readStoredValue(STORAGE_KEYS.projectId) || ENV_DEFAULTS.projectId,
    sessionId: readStoredValue(STORAGE_KEYS.sessionId) || ENV_DEFAULTS.sessionId,
  };
}

export function saveClientRuntimeSettings(
  partial: Partial<ClientRuntimeSettings>
): ClientRuntimeSettings {
  const current = readClientRuntimeSettings();
  const next: ClientRuntimeSettings = {
    apiBase: partial.apiBase ?? current.apiBase,
    apiKey: partial.apiKey ?? current.apiKey,
    tenantId: partial.tenantId ?? current.tenantId,
    projectId: partial.projectId ?? current.projectId,
    sessionId: partial.sessionId ?? current.sessionId,
  };

  writeStoredValue(STORAGE_KEYS.apiBase, next.apiBase);
  writeStoredValue(STORAGE_KEYS.apiKey, next.apiKey);
  writeStoredValue(STORAGE_KEYS.tenantId, next.tenantId);
  writeStoredValue(STORAGE_KEYS.projectId, next.projectId);
  writeStoredValue(STORAGE_KEYS.sessionId, next.sessionId);

  return next;
}

export function ensureSessionId(): string {
  const current = readClientRuntimeSettings();
  const sessionId = current.sessionId.trim() || createSessionId();

  if (sessionId !== current.sessionId) {
    saveClientRuntimeSettings({ sessionId });
  }

  return sessionId;
}

export function clearClientRuntimeStorage(): void {
  if (typeof window === "undefined") {
    return;
  }

  Object.values(STORAGE_KEYS).forEach((key) => {
    try {
      window.localStorage.removeItem(key);
    } catch {
      // Ignore storage failures.
    }
  });
}
