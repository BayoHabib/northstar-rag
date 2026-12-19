"use client";

import { motion } from "framer-motion";
import type { HealthReadyResponse, HealthVersionResponse } from "@/lib/api";

interface RuntimePanelProps {
  apiBase: string;
  tenantId: string;
  apiKey: string;
  projectId?: string;
  sessionId?: string;
  onApiBaseChange: (value: string) => void;
  onTenantIdChange: (value: string) => void;
  onApiKeyChange: (value: string) => void;
  onProjectIdChange?: (value: string) => void;
  onRotateSession?: () => void;
  ready?: HealthReadyResponse;
  version?: HealthVersionResponse;
  error?: string;
  onRefresh?: () => void;
}

function healthTone(status?: string): "success" | "warning" | "error" | "info" {
  if (!status) {
    return "info";
  }

  if (status === "ready" || status === "alive" || status === "ok") {
    return "success";
  }

  if (status === "not_ready") {
    return "warning";
  }

  return "error";
}

const toneClasses: Record<"success" | "warning" | "error" | "info", string> = {
  success:
    "border-[color:var(--color-success-light)] bg-[color:var(--color-success-light)] text-[color:var(--color-success)]",
  warning:
    "border-[color:var(--color-warning-light)] bg-[color:var(--color-warning-light)] text-[color:var(--color-warning)]",
  error:
    "border-[color:var(--color-error-light)] bg-[color:var(--color-error-light)] text-[color:var(--color-error)]",
  info:
    "border-[color:var(--color-info-light)] bg-[color:var(--color-info-light)] text-[color:var(--color-info)]",
};

export function RuntimePanel({
  apiBase,
  tenantId,
  apiKey,
  projectId,
  sessionId,
  onApiBaseChange,
  onTenantIdChange,
  onApiKeyChange,
  onProjectIdChange,
  onRotateSession,
  ready,
  version,
  error,
  onRefresh,
}: RuntimePanelProps) {
  const tone = healthTone(ready?.status);
  const statusText = error
    ? error
    : ready?.status
      ? `Backend ${ready.status}`
      : "Backend status unavailable";

  return (
    <motion.aside
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      className="rounded-[28px] border border-[color:var(--color-border)] bg-[color:var(--color-surface)] p-6 shadow-[var(--shadow-md)]"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="space-y-2">
          <p className="text-caption font-semibold uppercase tracking-[0.24em] text-[color:var(--color-text-secondary)]">
            Runtime config
          </p>
          <h2 className="text-h3 text-[color:var(--color-text)]">Backend connection</h2>
        </div>

        {onRefresh ? (
          <button
            type="button"
            onClick={onRefresh}
            className="rounded-full border border-[color:var(--color-border)] bg-[color:var(--color-bg)] px-3 py-2 text-caption-strong text-[color:var(--color-text)] transition hover:border-[color:var(--color-brand)] hover:bg-[color:var(--color-brand-pale)]"
          >
            Refresh
          </button>
        ) : null}
      </div>

      <div className={`mt-5 rounded-[20px] border px-4 py-4 ${toneClasses[tone]}`}>
        <p className="text-body-strong">{statusText}</p>
        <p className="mt-1 text-caption">
          {version?.service ? `${version.service} v${version.version}` : "Health endpoint not loaded yet"}
        </p>
        <p className="mt-1 text-caption">
          {ready?.profile ? `Profile: ${ready.profile}` : version?.assistant_profile ? `Profile: ${version.assistant_profile}` : ""}
        </p>
      </div>

      <div className="mt-5 space-y-4">
        <label className="block space-y-2">
          <span className="text-body-strong text-[color:var(--color-text)]">API base</span>
          <input
            value={apiBase}
            onChange={(event) => onApiBaseChange(event.target.value)}
            placeholder="http://localhost:8000"
            className="w-full rounded-[16px] border border-[color:var(--color-border)] bg-white px-4 py-3 text-body text-[color:var(--color-text)] shadow-[var(--shadow-sm)] outline-none transition placeholder:text-[color:var(--color-muted)] focus:border-[color:var(--color-brand)] focus:shadow-[var(--focus-ring)]"
          />
        </label>

        <label className="block space-y-2">
          <span className="text-body-strong text-[color:var(--color-text)]">Tenant ID</span>
          <input
            value={tenantId}
            onChange={(event) => onTenantIdChange(event.target.value)}
            placeholder="acme"
            className="w-full rounded-[16px] border border-[color:var(--color-border)] bg-white px-4 py-3 text-body text-[color:var(--color-text)] shadow-[var(--shadow-sm)] outline-none transition placeholder:text-[color:var(--color-muted)] focus:border-[color:var(--color-brand)] focus:shadow-[var(--focus-ring)]"
          />
        </label>

        <label className="block space-y-2">
          <span className="text-body-strong text-[color:var(--color-text)]">API key</span>
          <input
            value={apiKey}
            onChange={(event) => onApiKeyChange(event.target.value)}
            type="password"
            placeholder="secret key"
            className="w-full rounded-[16px] border border-[color:var(--color-border)] bg-white px-4 py-3 text-body text-[color:var(--color-text)] shadow-[var(--shadow-sm)] outline-none transition placeholder:text-[color:var(--color-muted)] focus:border-[color:var(--color-brand)] focus:shadow-[var(--focus-ring)]"
          />
        </label>

        {typeof onProjectIdChange === "function" ? (
          <label className="block space-y-2">
            <span className="text-body-strong text-[color:var(--color-text)]">Project ID</span>
            <input
              value={projectId || ""}
              onChange={(event) => onProjectIdChange(event.target.value)}
              placeholder="northstar-support"
              className="w-full rounded-[16px] border border-[color:var(--color-border)] bg-white px-4 py-3 text-body text-[color:var(--color-text)] shadow-[var(--shadow-sm)] outline-none transition placeholder:text-[color:var(--color-muted)] focus:border-[color:var(--color-brand)] focus:shadow-[var(--focus-ring)]"
            />
          </label>
        ) : null}

        {typeof onRotateSession === "function" ? (
          <div className="rounded-[18px] border border-[color:var(--color-border-light)] bg-[color:var(--color-bg)] p-4">
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="text-body-strong text-[color:var(--color-text)]">Session ID</p>
                <p className="mt-1 font-mono text-[11px] text-[color:var(--color-text-secondary)]">
                  {sessionId || "not initialized"}
                </p>
              </div>
              <button
                type="button"
                onClick={onRotateSession}
                className="rounded-full border border-[color:var(--color-border)] bg-white px-3 py-2 text-caption-strong text-[color:var(--color-text)] transition hover:border-[color:var(--color-brand)] hover:bg-[color:var(--color-brand-pale)]"
              >
                Rotate
              </button>
            </div>
          </div>
        ) : null}
      </div>
    </motion.aside>
  );
}
