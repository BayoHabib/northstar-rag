"use client";

import { motion } from "framer-motion";

export type DemoPanelState =
  | "idle"
  | "loading-settings"
  | "loading-corpus"
  | "running"
  | "ready"
  | "error";

interface DemoPanelProps {
  demoState: DemoPanelState;
  demoMessage?: string | null;
  showAdvanced: boolean;
  onToggleAdvanced: () => void;
  onLoadDemoSettings: () => void;
  onLoadDemoCorpus: () => void;
  onRunGuidedDemo: () => void;
  onPrepareQuestion: (question: string) => void;
}

const STORY_PROMPTS = [
  "What is our return policy?",
  "How fast do orders ship?",
  "What does the warranty cover?",
];

function stateTone(state: DemoPanelState): "success" | "warning" | "error" | "info" {
  switch (state) {
    case "ready":
      return "success";
    case "loading-settings":
    case "loading-corpus":
    case "running":
      return "warning";
    case "error":
      return "error";
    default:
      return "info";
  }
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

export function DemoPanel({
  demoState,
  demoMessage,
  showAdvanced,
  onToggleAdvanced,
  onLoadDemoSettings,
  onLoadDemoCorpus,
  onRunGuidedDemo,
  onPrepareQuestion,
}: DemoPanelProps) {
  const tone = stateTone(demoState);

  return (
    <motion.section
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      className="relative overflow-hidden rounded-[28px] border border-[color:var(--color-border)] bg-[linear-gradient(180deg,_rgba(255,255,255,0.96),_rgba(247,250,246,0.98))] p-6 shadow-[var(--shadow-md)]"
    >
      <div className="absolute inset-0 bg-[radial-gradient(circle_at_top_right,_rgba(31,122,99,0.10),_transparent_36%),radial-gradient(circle_at_bottom_left,_rgba(44,90,160,0.08),_transparent_32%)]" />

      <div className="relative space-y-5">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="space-y-2">
            <p className="text-caption font-semibold uppercase tracking-[0.24em] text-[color:var(--color-text-secondary)]">
              Client demo
            </p>
            <h2 className="text-h3 text-[color:var(--color-text)]">Premium walkthrough</h2>
            <p className="max-w-md text-body text-[color:var(--color-text-secondary)]">
              One click loads a credible support corpus, then asks a question that proves grounded
              answers, visible sources, and traceability.
            </p>
          </div>

          <div className={`inline-flex w-fit items-center rounded-full border px-3 py-2 text-caption-strong ${toneClasses[tone]}`}>
            {demoState === "ready"
              ? "Demo ready"
              : demoState === "running"
                ? "Running story"
                : demoState === "loading-corpus"
                  ? "Loading corpus"
                  : demoState === "loading-settings"
                    ? "Loading settings"
                    : demoState === "error"
                      ? "Needs attention"
                      : "Standby"}
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-3">
          <div className="rounded-[20px] border border-[color:var(--color-border-light)] bg-white/80 p-4">
            <p className="text-caption font-semibold uppercase tracking-[0.18em] text-[color:var(--color-text-secondary)]">
              Step 1
            </p>
            <p className="mt-1 text-body-strong text-[color:var(--color-text)]">Load demo settings</p>
            <p className="mt-2 text-caption text-[color:var(--color-text-secondary)]">
              Set your backend and API key in advanced settings before starting.
            </p>
          </div>
          <div className="rounded-[20px] border border-[color:var(--color-border-light)] bg-white/80 p-4">
            <p className="text-caption font-semibold uppercase tracking-[0.18em] text-[color:var(--color-text-secondary)]">
              Step 2
            </p>
            <p className="mt-1 text-body-strong text-[color:var(--color-text)]">Seed the corpus</p>
            <p className="mt-2 text-caption text-[color:var(--color-text-secondary)]">
              Ingests a curated support knowledge base with real-looking policies and FAQs.
            </p>
          </div>
          <div className="rounded-[20px] border border-[color:var(--color-border-light)] bg-white/80 p-4">
            <p className="text-caption font-semibold uppercase tracking-[0.18em] text-[color:var(--color-text-secondary)]">
              Step 3
            </p>
            <p className="mt-1 text-body-strong text-[color:var(--color-text)]">Show the proof</p>
            <p className="mt-2 text-caption text-[color:var(--color-text-secondary)]">
              Ask a question and immediately surface sources, trace ID, and follow-up history.
            </p>
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <button
            type="button"
            onClick={onLoadDemoSettings}
            className="rounded-[18px] border border-[color:var(--color-border)] bg-[color:var(--color-bg)] px-4 py-3 text-left transition hover:border-[color:var(--color-brand)] hover:bg-[color:var(--color-brand-pale)]"
          >
            <p className="text-body-strong text-[color:var(--color-text)]">Load demo settings</p>
            <p className="mt-1 text-caption text-[color:var(--color-text-secondary)]">
              Starts a new session for the Northstar project.
            </p>
          </button>

          <button
            type="button"
            onClick={onLoadDemoCorpus}
            className="rounded-[18px] border border-[color:var(--color-border)] bg-[color:var(--color-bg)] px-4 py-3 text-left transition hover:border-[color:var(--color-brand)] hover:bg-[color:var(--color-brand-pale)]"
          >
            <p className="text-body-strong text-[color:var(--color-text)]">Load demo corpus</p>
            <p className="mt-1 text-caption text-[color:var(--color-text-secondary)]">
              Ingests a curated set of support docs into the backend.
            </p>
          </button>
        </div>

        <div className="space-y-3 rounded-[24px] border border-[color:var(--color-border-light)] bg-white/80 p-4">
          <div className="flex items-center justify-between gap-3">
            <div>
              <p className="text-body-strong text-[color:var(--color-text)]">Run guided question</p>
              <p className="text-caption text-[color:var(--color-text-secondary)]">
                Select a question the client can understand in one glance.
              </p>
            </div>
            <button
              type="button"
              onClick={onRunGuidedDemo}
              className="rounded-full bg-[color:var(--color-brand)] px-4 py-2 text-caption-strong text-white transition hover:bg-[color:var(--color-brand-strong)]"
            >
              Run demo
            </button>
          </div>

          <div className="flex flex-wrap gap-2">
            {STORY_PROMPTS.map((prompt) => (
              <button
                key={prompt}
                type="button"
                onClick={() => onPrepareQuestion(prompt)}
                className="rounded-full border border-[color:var(--color-border)] bg-white px-3 py-2 text-caption-strong text-[color:var(--color-text)] transition hover:border-[color:var(--color-brand)] hover:bg-[color:var(--color-brand-pale)]"
              >
                {prompt}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-caption text-[color:var(--color-text-secondary)]">
            {demoMessage || "Designed to be explained live in under 10 minutes."}
          </p>

          <button
            type="button"
            onClick={onToggleAdvanced}
            className="rounded-full border border-[color:var(--color-border)] bg-white px-4 py-2 text-caption-strong text-[color:var(--color-text)] transition hover:border-[color:var(--color-brand)] hover:bg-[color:var(--color-brand-pale)]"
          >
            {showAdvanced ? "Hide advanced" : "Show advanced"}
          </button>
        </div>
      </div>
    </motion.section>
  );
}
