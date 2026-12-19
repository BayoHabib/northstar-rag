"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { flushSync } from "react-dom";
import { Ask } from "@/components/Ask";
import { Answer } from "@/components/Answer";
import { DemoPanel, type DemoPanelState } from "@/components/DemoPanel";
import { Feedback } from "@/components/Feedback";
import { HistoryPanel, type HistoryItem } from "@/components/HistoryPanel";
import { RuntimePanel } from "@/components/RuntimePanel";
import { ApiError, askQuestion, fetchBackendStatus, ingestDocument } from "@/lib/api";
import {
  createSessionId,
  readClientRuntimeSettings,
  saveClientRuntimeSettings,
  type ClientRuntimeSettings,
} from "@/lib/runtime";

const HISTORY_STORAGE_KEY = "rag.ui.history.v1";
const MAX_HISTORY_ITEMS = 10;
const DEMO_PROJECT_ID = "northstar-support";
const DEMO_GUIDED_QUESTION = "What is our return policy?";

const DEMO_CORPUS = [
  {
    source_uri: "file://northstar-returns.md",
    content:
      "Northstar Outfitters accepts returns within 30 days of delivery if items are unused and in original packaging. A receipt or order number is required. Refunds are issued to the original payment method after inspection.",
    metadata: {
      project_id: DEMO_PROJECT_ID,
      document_type: "policy",
      audience: "support",
      scenario: "returns",
    },
  },
  {
    source_uri: "file://northstar-shipping.md",
    content:
      "Standard shipping typically arrives in 3 to 5 business days. Expedited shipping arrives in 1 to 2 business days. Orders placed after 2 p.m. local warehouse time ship the next business day.",
    metadata: {
      project_id: DEMO_PROJECT_ID,
      document_type: "faq",
      audience: "support",
      scenario: "shipping",
    },
  },
  {
    source_uri: "file://northstar-warranty.md",
    content:
      "Northstar gear includes a one-year limited warranty against manufacturing defects. Normal wear, accidental damage, and improper care are excluded. Warranty claims require proof of purchase and photos of the defect.",
    metadata: {
      project_id: DEMO_PROJECT_ID,
      document_type: "policy",
      audience: "support",
      scenario: "warranty",
    },
  },
];

function loadHistory(): HistoryItem[] {
  if (typeof window === "undefined") {
    return [];
  }

  try {
    const raw = window.localStorage.getItem(HISTORY_STORAGE_KEY);
    if (!raw) {
      return [];
    }

    const parsed = JSON.parse(raw) as HistoryItem[];
    if (!Array.isArray(parsed)) {
      return [];
    }

    return parsed.filter(
      (item): item is HistoryItem =>
        typeof item?.id === "string" &&
        typeof item?.question === "string" &&
        typeof item?.answer === "string" &&
        typeof item?.traceId === "string" &&
        typeof item?.modelIdentifier === "string" &&
        Array.isArray(item?.sources) &&
        typeof item?.createdAt === "string"
    );
  } catch {
    return [];
  }
}

function saveHistory(items: HistoryItem[]): void {
  if (typeof window === "undefined") {
    return;
  }

  try {
    window.localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(items.slice(0, MAX_HISTORY_ITEMS)));
  } catch {
    // Ignore storage failures in hardened browsers or private mode.
  }
}

function sanitizeQuestion(question: string): string {
  return question.trim().replace(/\s+/g, " ");
}

export default function Home() {
  const [state, setState] = useState<"empty" | "loading" | "answer" | "error" | "rate-limited">(
    "empty"
  );
  const [demoState, setDemoState] = useState<DemoPanelState>("idle");
  const [demoMessage, setDemoMessage] = useState<string | null>(null);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [answerData, setAnswerData] = useState<HistoryItem | null>(null);
  const [feedbackState, setFeedbackState] = useState<"idle" | "submitted">("idle");
  const [showFeedbackComposer, setShowFeedbackComposer] = useState(false);
  const [question, setQuestion] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | undefined>(undefined);
  const [retryAfterSeconds, setRetryAfterSeconds] = useState<number | undefined>(undefined);
  const [historyItems, setHistoryItems] = useState<HistoryItem[]>([]);
  const [runtimeSettings, setRuntimeSettings] = useState<ClientRuntimeSettings>(() =>
    readClientRuntimeSettings()
  );
  const [backendStatus, setBackendStatus] = useState<{
    ready?: Awaited<ReturnType<typeof fetchBackendStatus>>["ready"];
    version?: Awaited<ReturnType<typeof fetchBackendStatus>>["version"];
    error?: string;
  }>({});

  useEffect(() => {
    const storedSettings = readClientRuntimeSettings();
    const nextSessionId = storedSettings.sessionId.trim() || createSessionId();
    setRuntimeSettings({
      ...storedSettings,
      sessionId: nextSessionId,
    });
    saveClientRuntimeSettings({ sessionId: nextSessionId });
    setHistoryItems(loadHistory());

    void (async () => {
      try {
        const snapshot = await fetchBackendStatus();
        setBackendStatus({
          ready: snapshot.ready,
          version: snapshot.version,
          error: snapshot.error,
        });
      } catch (error) {
        setBackendStatus({
          error: error instanceof Error ? error.message : "Unable to load backend status.",
        });
      }
    })();
  }, []);

  const persistRuntime = (partial: Partial<ClientRuntimeSettings>) => {
    const next = saveClientRuntimeSettings(partial);
    setRuntimeSettings(next);
    return next;
  };

  const refreshBackendStatus = async () => {
    try {
      const snapshot = await fetchBackendStatus();
      setBackendStatus({
        ready: snapshot.ready,
        version: snapshot.version,
        error: snapshot.error,
      });
    } catch (error) {
      setBackendStatus({
        error: error instanceof Error ? error.message : "Unable to load backend status.",
      });
    }
  };

  const loadDemoSettings = (): ClientRuntimeSettings => {
    const next = persistRuntime({
      projectId: DEMO_PROJECT_ID,
      sessionId: createSessionId(),
    });

    setDemoState("ready");
    setDemoMessage("Demo settings loaded for a frictionless client walkthrough.");
    return next;
  };

  const loadDemoCorpus = async (runtimeOverride?: ClientRuntimeSettings) => {
    const runtime = runtimeOverride ?? runtimeSettings;
    setDemoState("loading-corpus");
    setDemoMessage("Seeding the support corpus with curated retail documents...");

    for (const document of DEMO_CORPUS) {
      try {
        await ingestDocument(
          {
            content: document.content,
            source_uri: document.source_uri,
            metadata: document.metadata,
            tenantId: runtime.tenantId || undefined,
            projectId: DEMO_PROJECT_ID,
          },
          runtime.apiKey
        );
      } catch (error) {
        if (error instanceof ApiError && error.status === 409) {
          continue;
        }

        throw error;
      }
    }

    setDemoState("ready");
    setDemoMessage("Corpus loaded. Ask the guided question to show grounded answers and citations.");
  };

  const runGuidedDemo = async () => {
    try {
      const demoRuntime = loadDemoSettings();
      await loadDemoCorpus(demoRuntime);
      setDemoState("running");
      setDemoMessage("Guided demo running. The answer, sources, and trace ID are now visible.");
      await submitQuestion(DEMO_GUIDED_QUESTION, demoRuntime);
    } catch (error) {
      setDemoState("error");
      setDemoMessage(error instanceof Error ? error.message : "Demo setup failed.");
    }
  };

  const saveQuestionToHistory = (item: HistoryItem) => {
    setHistoryItems((current) => {
      const next = [item, ...current.filter((entry) => entry.id !== item.id)].slice(0, MAX_HISTORY_ITEMS);
      saveHistory(next);
      return next;
    });
  };

  const clearHistory = () => {
    setHistoryItems([]);
    saveHistory([]);
  };

  const selectHistoryItem = (item: HistoryItem) => {
    setQuestion(item.question);
    setAnswerData(item);
    setState("answer");
    setShowFeedbackComposer(false);
    setFeedbackState("idle");
    setErrorMessage(undefined);
    setRetryAfterSeconds(undefined);
  };

  const submitQuestion = async (overrideQuestion?: string, runtimeOverride?: ClientRuntimeSettings) => {
    const sourceQuestion = overrideQuestion ?? question;
    const trimmedQuestion = sanitizeQuestion(sourceQuestion);

    if (!trimmedQuestion) {
      return;
    }

    if (overrideQuestion !== undefined) {
      flushSync(() => {
        setQuestion(trimmedQuestion);
      });
    }

    setState("loading");
    setErrorMessage(undefined);
    setRetryAfterSeconds(undefined);

    try {
      const activeRuntime = runtimeOverride ?? runtimeSettings;
      const response = await askQuestion({
        question: trimmedQuestion,
        sessionId: activeRuntime.sessionId,
        tenantId: activeRuntime.tenantId,
      }, activeRuntime.apiKey);

      const nextAnswer: HistoryItem = {
        id: response.trace_id,
        question: trimmedQuestion,
        answer: response.answer_text,
        traceId: response.trace_id,
        modelIdentifier: response.model_identifier,
        sources: response.sources.map((source) => ({
          sourceId: source.source_id,
          relevanceScore: source.relevance_score,
          excerpt: source.excerpt,
        })),
        createdAt: new Date().toISOString(),
      };

      setAnswerData(nextAnswer);
      setState("answer");
      setFeedbackState("idle");
      setShowFeedbackComposer(true);
      saveQuestionToHistory(nextAnswer);
    } catch (error) {
      const message = error instanceof Error ? error.message : "An unexpected error occurred";
      setErrorMessage(message);

      if (error instanceof ApiError && error.status === 429) {
        setRetryAfterSeconds(error.retryAfterSeconds);
        setState("rate-limited");
      } else {
        setState("error");
      }
    }
  };

  const handleQuestionChange = (value: string) => {
    flushSync(() => {
      setQuestion(value);
    });

    if (state === "error" || state === "rate-limited") {
      setState("empty");
      setErrorMessage(undefined);
      setRetryAfterSeconds(undefined);
    }
  };

  const handleQuickPromptSelect = (prompt: string) => {
    flushSync(() => {
      setQuestion(prompt);
    });
    if (state === "error" || state === "rate-limited") {
      setState("empty");
      setErrorMessage(undefined);
      setRetryAfterSeconds(undefined);
    }
  };

  const backendLabel = backendStatus.ready
    ? `Backend ${backendStatus.ready.status} - ${runtimeSettings.apiBase.replace(/^https?:\/\//, "")}`
    : backendStatus.error
      ? "Backend unavailable"
      : `Connecting to ${runtimeSettings.apiBase.replace(/^https?:\/\//, "")}`;

  return (
    <main className="min-h-screen bg-[radial-gradient(circle_at_top,_rgba(31,122,99,0.12),_transparent_28%),linear-gradient(180deg,_#f6f7f4_0%,_#eef4ef_100%)] px-4 py-8 sm:px-6 lg:px-8">
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-6">
        <section className="rounded-[32px] border border-[color:var(--color-border)] bg-[linear-gradient(135deg,_rgba(255,255,255,0.96),_rgba(246,247,244,0.96))] p-6 shadow-[var(--shadow-lg)] sm:p-8">
          <div className="flex flex-col gap-6 lg:flex-row lg:items-end lg:justify-between">
            <div className="space-y-4">
              <div className="inline-flex w-fit items-center gap-2 rounded-full border border-[color:var(--color-border-light)] bg-[color:var(--color-brand-pale)] px-3 py-2 text-caption-strong text-[color:var(--color-brand-strong)]">
                <span className="h-2 w-2 rounded-full bg-[color:var(--color-success)]" />
                Client premium demo
              </div>
              <div className="space-y-3">
                <p className="text-caption font-semibold uppercase tracking-[0.24em] text-[color:var(--color-text-secondary)]">
                  Northstar support intelligence
                </p>
                <h1 className="max-w-3xl text-display text-[color:var(--color-text)]">
                  Show answers, sources, and proof in one polished flow.
                </h1>
                <p className="max-w-3xl text-body text-[color:var(--color-text-secondary)]">
                  This workspace is designed for a live client walkthrough: seed a curated support
                  corpus, ask a business question, and surface grounded evidence with traceable
                  provenance.
                </p>
              </div>
              <div className="flex flex-wrap gap-3">
                <Link
                  href="/ingestion"
                  className="rounded-full bg-[color:var(--color-brand)] px-4 py-3 text-body-strong text-white transition hover:bg-[color:var(--color-brand-strong)]"
                >
                  Open ingestion
                </Link>
                <button
                  type="button"
                  onClick={runGuidedDemo}
                  className="rounded-full border border-[color:var(--color-border)] bg-white px-4 py-3 text-body-strong text-[color:var(--color-text)] transition hover:border-[color:var(--color-brand)] hover:bg-[color:var(--color-brand-pale)]"
                >
                  Run guided demo
                </button>
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-3 lg:w-[32rem]">
              <div className="rounded-[20px] border border-[color:var(--color-border-light)] bg-white/80 p-4">
                <p className="text-caption font-semibold uppercase tracking-[0.18em] text-[color:var(--color-text-secondary)]">
                  Value
                </p>
                <p className="mt-2 text-h4 text-[color:var(--color-text)]">Grounded</p>
                <p className="mt-1 text-caption text-[color:var(--color-text-secondary)]">
                  Every answer points to a source.
                </p>
              </div>
              <div className="rounded-[20px] border border-[color:var(--color-border-light)] bg-white/80 p-4">
                <p className="text-caption font-semibold uppercase tracking-[0.18em] text-[color:var(--color-text-secondary)]">
                  Proof
                </p>
                <p className="mt-2 text-h4 text-[color:var(--color-text)]">Traceable</p>
                <p className="mt-1 text-caption text-[color:var(--color-text-secondary)]">
                  Every interaction gets a trace ID.
                </p>
              </div>
              <div className="rounded-[20px] border border-[color:var(--color-border-light)] bg-white/80 p-4">
                <p className="text-caption font-semibold uppercase tracking-[0.18em] text-[color:var(--color-text-secondary)]">
                  Demo time
                </p>
                <p className="mt-2 text-h4 text-[color:var(--color-text)]">One click</p>
                <p className="mt-1 text-caption text-[color:var(--color-text-secondary)]">
                  Seed, ask, and prove in under a minute.
                </p>
              </div>
            </div>
          </div>
        </section>

        <DemoPanel
          demoState={demoState}
          demoMessage={demoMessage}
          showAdvanced={showAdvanced}
          onToggleAdvanced={() => setShowAdvanced((current) => !current)}
          onLoadDemoSettings={loadDemoSettings}
          onLoadDemoCorpus={() => {
            void loadDemoCorpus();
          }}
          onRunGuidedDemo={() => {
            void runGuidedDemo();
          }}
          onPrepareQuestion={(value) => {
            flushSync(() => {
              setQuestion(value);
            });
          }}
        />

        <div className="grid gap-6 lg:grid-cols-[1.6fr_0.8fr]">
          <div className="space-y-6">
            <Ask
              question={question}
              onQuestionChange={handleQuestionChange}
              onSubmitQuestion={submitQuestion}
              onQuickPromptSelect={handleQuickPromptSelect}
              onRetry={submitQuestion}
              state={state}
              isSubmitting={state === "loading"}
              apiStatusLabel={backendLabel}
              errorMessage={errorMessage}
              retryAfterSeconds={retryAfterSeconds}
            />

            {state === "answer" && answerData && (
              <Answer
                answer={answerData.answer}
                sources={answerData.sources}
                traceId={answerData.traceId}
                modelIdentifier={answerData.modelIdentifier}
              />
            )}

            {state === "answer" && answerData && showFeedbackComposer && feedbackState === "idle" && (
              <Feedback
                traceId={answerData.traceId}
                onSubmitted={() => {
                  setShowFeedbackComposer(false);
                  setFeedbackState("submitted");
                }}
              />
            )}

            {feedbackState === "submitted" && state === "answer" && answerData && (
              <div className="rounded-[20px] border border-[color:var(--color-success-light)] bg-[color:var(--color-success-light)] p-4 text-[color:var(--color-success)] shadow-[var(--shadow-sm)]">
                Thank you for your feedback.
              </div>
            )}
          </div>

          <div className="space-y-6">
            {showAdvanced ? (
              <RuntimePanel
                apiBase={runtimeSettings.apiBase}
                tenantId={runtimeSettings.tenantId}
                apiKey={runtimeSettings.apiKey}
                sessionId={runtimeSettings.sessionId}
                onApiBaseChange={(value) => persistRuntime({ apiBase: value })}
                onTenantIdChange={(value) => persistRuntime({ tenantId: value })}
                onApiKeyChange={(value) => persistRuntime({ apiKey: value })}
                onRotateSession={() => {
                  const sessionId = createSessionId();
                  persistRuntime({ sessionId });
                }}
                ready={backendStatus.ready}
                version={backendStatus.version}
                error={backendStatus.error}
                onRefresh={refreshBackendStatus}
              />
            ) : (
              <div className="rounded-[28px] border border-[color:var(--color-border)] bg-[color:var(--color-surface)] p-6 shadow-[var(--shadow-md)]">
                <div className="space-y-3">
                  <p className="text-caption font-semibold uppercase tracking-[0.24em] text-[color:var(--color-text-secondary)]">
                    Advanced controls hidden
                  </p>
                  <h2 className="text-h3 text-[color:var(--color-text)]">Keep the demo clean</h2>
                  <p className="text-body text-[color:var(--color-text-secondary)]">
                    The runtime panel is tucked away so clients see the product story first. Open
                    advanced settings only when you need API base, tenant, or key editing.
                  </p>
                  <div className="rounded-[20px] border border-[color:var(--color-border-light)] bg-[color:var(--color-bg)] p-4">
                    <p className="text-body-strong text-[color:var(--color-text)]">Current status</p>
                    <p className="mt-1 text-body text-[color:var(--color-text-secondary)]">
                      {backendLabel}
                    </p>
                  </div>
                </div>
              </div>
            )}

            <HistoryPanel items={historyItems} onSelectItem={selectHistoryItem} onClear={clearHistory} />
          </div>
        </div>
      </div>
    </main>
  );
}
