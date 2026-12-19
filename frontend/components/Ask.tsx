"use client";

import clsx from "clsx";
import { motion } from "framer-motion";
import type { KeyboardEvent } from "react";

export type AskState = "empty" | "loading" | "answer" | "error" | "rate-limited";

interface AskProps {
  question: string;
  onQuestionChange: (value: string) => void;
  onSubmitQuestion: () => void;
  onQuickPromptSelect?: (prompt: string) => void;
  onRetry?: () => void;
  state: AskState;
  isSubmitting?: boolean;
  apiStatusLabel?: string;
  quickPrompts?: string[];
  errorMessage?: string;
  retryAfterSeconds?: number;
}

const DEFAULT_PROMPTS = [
  "What is your return policy?",
  "Tell me about shipping times",
  "How do I contact support?",
];

function formatRetryDelay(retryAfterSeconds?: number): string {
  if (typeof retryAfterSeconds !== "number" || Number.isNaN(retryAfterSeconds)) {
    return "a moment";
  }

  return `${retryAfterSeconds} second${retryAfterSeconds === 1 ? "" : "s"}`;
}

export function Ask({
  question,
  onQuestionChange,
  onSubmitQuestion,
  onQuickPromptSelect,
  onRetry,
  state,
  isSubmitting = false,
  apiStatusLabel = "API ready",
  quickPrompts = DEFAULT_PROMPTS,
  errorMessage,
  retryAfterSeconds,
}: AskProps) {
  const trimmedQuestion = question.trim();
  const canSubmit = trimmedQuestion.length > 0 && !isSubmitting;

  const handleSubmit = () => {
    if (!canSubmit) {
      return;
    }

    onSubmitQuestion();
  };

  const handleTextChange = (nextValue: string) => {
    onQuestionChange(nextValue);
  };

  const handlePromptClick = (prompt: string) => {
    onQuestionChange(prompt);
    onQuickPromptSelect?.(prompt);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
      event.preventDefault();
      handleSubmit();
    }
  };

  return (
    <motion.section
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      className="relative overflow-hidden rounded-[28px] border border-[color:var(--color-border)] bg-[color:var(--color-surface)] shadow-[var(--shadow-lg)]"
    >
      <div className="absolute inset-0 bg-[radial-gradient(circle_at_top_right,_rgba(31,122,99,0.12),_transparent_36%),radial-gradient(circle_at_bottom_left,_rgba(44,90,160,0.10),_transparent_34%)]" />

      <div className="relative space-y-6 p-6 sm:p-8">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="space-y-3">
            <p className="text-caption font-semibold uppercase tracking-[0.24em] text-[color:var(--color-text-secondary)]">
              Support Assistant
            </p>
            <div className="space-y-2">
              <h1 className="text-h1 text-[color:var(--color-text)]">Ask a question</h1>
              <p className="max-w-2xl text-body text-[color:var(--color-text-secondary)]">
                Use the knowledge base to answer customer questions, surface sources, and keep a
                traceable audit trail for every response.
              </p>
            </div>
          </div>

          <div
            data-testid="api-status"
            className="inline-flex w-fit items-center gap-2 rounded-full border border-[color:var(--color-border-light)] bg-[color:var(--color-brand-pale)] px-3 py-2 text-caption-strong text-[color:var(--color-brand-strong)]"
          >
            <span className="h-2 w-2 rounded-full bg-[color:var(--color-success)]" />
            {apiStatusLabel}
          </div>
        </div>

        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            handleSubmit();
          }}
        >
          <label className="block space-y-2">
            <div className="flex items-center justify-between gap-3">
              <span className="text-body-strong text-[color:var(--color-text)]">Your question</span>
              <span className="text-caption text-[color:var(--color-text-secondary)]">
                {trimmedQuestion.length}/2048
              </span>
            </div>

            <textarea
              data-testid="ask-input"
              value={question}
              onChange={(event) => {
                const nextValue = event.target.value;
                handleTextChange(nextValue);
              }}
              onInput={(event) => {
                const nextValue = event.currentTarget.value;
                handleTextChange(nextValue);
              }}
              onKeyDown={handleKeyDown}
              disabled={isSubmitting}
              maxLength={2048}
              rows={5}
              placeholder="Ask about returns, shipping, account access, billing, or any other support topic."
              className={clsx(
                "w-full resize-none rounded-[18px] border border-[color:var(--color-border)] bg-white px-4 py-4 text-body text-[color:var(--color-text)] shadow-[var(--shadow-sm)] outline-none transition",
                "placeholder:text-[color:var(--color-muted)] focus:border-[color:var(--color-brand)] focus:shadow-[var(--focus-ring)] disabled:cursor-not-allowed disabled:bg-[color:var(--color-bg)]"
              )}
            />
          </label>

          <div className="flex flex-wrap gap-2">
            {quickPrompts.map((prompt) => (
              <button
                key={prompt}
                data-testid="quick-prompt"
                type="button"
                onClick={() => handlePromptClick(prompt)}
                className="rounded-full border border-[color:var(--color-border)] bg-[color:var(--color-bg)] px-3 py-2 text-caption-strong text-[color:var(--color-text)] transition hover:border-[color:var(--color-brand)] hover:bg-[color:var(--color-brand-pale)]"
              >
                {prompt}
              </button>
            ))}
          </div>

          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-caption text-[color:var(--color-text-secondary)]">
              Press <span className="font-semibold">Ctrl/Cmd + Enter</span> to submit faster.
            </p>

            <div className="flex flex-wrap gap-3">
              {(state === "error" || state === "rate-limited") && onRetry ? (
                <button
                  type="button"
                  onClick={onRetry}
                  className="rounded-full border border-[color:var(--color-border)] bg-white px-4 py-3 text-body-strong text-[color:var(--color-text)] transition hover:border-[color:var(--color-brand)] hover:bg-[color:var(--color-brand-pale)]"
                >
                  Retry last question
                </button>
              ) : null}

              <button
                data-testid="ask-submit"
                type="submit"
                disabled={!canSubmit}
                className="rounded-full bg-[color:var(--color-brand)] px-5 py-3 text-body-strong text-white shadow-[var(--shadow-sm)] transition hover:bg-[color:var(--color-brand-strong)] disabled:cursor-not-allowed disabled:bg-[color:var(--color-muted)]"
              >
                {isSubmitting ? "Searching..." : "Ask question"}
              </button>
            </div>
          </div>
        </form>

        <div className="space-y-4">
          {state === "empty" ? (
            <div
              data-testid="state-empty"
              className="rounded-[20px] border border-dashed border-[color:var(--color-border)] bg-[color:var(--color-bg)] px-4 py-4 text-body text-[color:var(--color-text-secondary)]"
            >
              Start with a concrete question. The assistant will return an answer, sources, and a
              trace ID you can share with support.
            </div>
          ) : null}

          {state === "loading" ? (
            <div
              data-testid="state-loading"
              className="rounded-[20px] border border-[color:var(--color-brand-pale)] bg-[color:var(--color-brand-pale)] px-4 py-4 text-body text-[color:var(--color-brand-strong)]"
            >
              <div className="flex items-center gap-3">
                <span className="h-3 w-3 animate-pulse rounded-full bg-[color:var(--color-brand)]" />
                <span>Searching documents and assembling the answer...</span>
              </div>
            </div>
          ) : null}

          {state === "answer" ? (
            <div
              data-testid="state-answer"
              className="rounded-[20px] border border-[color:var(--color-success-light)] bg-[color:var(--color-success-light)] px-4 py-4 text-body text-[color:var(--color-success)]"
            >
              Answer ready. You can refine the question or leave feedback below.
            </div>
          ) : null}

          {state === "error" ? (
            <div
              data-testid="state-error"
              className="rounded-[20px] border border-[color:var(--color-error-light)] bg-[color:var(--color-error-light)] px-4 py-4 text-body text-[color:var(--color-error)]"
            >
              <div className="space-y-3">
                <p className="font-semibold">An error occurred while answering this question.</p>
                <p>{errorMessage || "The backend returned an error. Please retry."}</p>
                <button
                  type="button"
                  onClick={onRetry ?? handleSubmit}
                  className="rounded-full bg-[color:var(--color-error)] px-4 py-2 text-body-strong text-white transition hover:opacity-90"
                >
                  Try again
                </button>
              </div>
            </div>
          ) : null}

          {state === "rate-limited" ? (
            <div
              data-testid="state-rate-limited"
              className="rounded-[20px] border border-[color:var(--color-warning-light)] bg-[color:var(--color-warning-light)] px-4 py-4 text-body text-[color:var(--color-warning)]"
            >
              <div className="space-y-3">
                <p className="font-semibold">Too many requests.</p>
                <p>
                  Try again in {formatRetryDelay(retryAfterSeconds)}. The last question is still
                  in the composer.
                </p>
                <button
                  type="button"
                  onClick={onRetry ?? handleSubmit}
                  className="rounded-full bg-[color:var(--color-warning)] px-4 py-2 text-body-strong text-white transition hover:opacity-90"
                >
                  Retry now
                </button>
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </motion.section>
  );
}
