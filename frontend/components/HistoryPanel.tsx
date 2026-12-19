"use client";

import { motion } from "framer-motion";

export interface HistoryItem {
  id: string;
  question: string;
  answer: string;
  traceId: string;
  modelIdentifier: string;
  sources: Array<{
    sourceId: string;
    relevanceScore: number;
    excerpt: string;
  }>;
  createdAt: string;
}

interface HistoryPanelProps {
  items: HistoryItem[];
  onSelectItem: (item: HistoryItem) => void;
  onClear: () => void;
}

function formatTimestamp(value: string): string {
  try {
    return new Intl.DateTimeFormat(undefined, {
      hour: "2-digit",
      minute: "2-digit",
      month: "short",
      day: "numeric",
    }).format(new Date(value));
  } catch {
    return value;
  }
}

export function HistoryPanel({ items, onSelectItem, onClear }: HistoryPanelProps) {
  return (
    <motion.aside
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      className="rounded-[28px] border border-[color:var(--color-border)] bg-[color:var(--color-surface)] p-6 shadow-[var(--shadow-md)]"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="space-y-2">
          <p className="text-caption font-semibold uppercase tracking-[0.24em] text-[color:var(--color-text-secondary)]">
            Session history
          </p>
          <h2 className="text-h3 text-[color:var(--color-text)]">Recent questions</h2>
        </div>

        <button
          type="button"
          onClick={onClear}
          disabled={items.length === 0}
          className="rounded-full border border-[color:var(--color-border)] bg-[color:var(--color-bg)] px-3 py-2 text-caption-strong text-[color:var(--color-text)] transition hover:border-[color:var(--color-brand)] hover:bg-[color:var(--color-brand-pale)] disabled:cursor-not-allowed disabled:opacity-50"
        >
          Clear
        </button>
      </div>

      {items.length === 0 ? (
        <div className="mt-5 rounded-[20px] border border-dashed border-[color:var(--color-border)] bg-[color:var(--color-bg)] p-4 text-body text-[color:var(--color-text-secondary)]">
          Answers you generate in this browser session will appear here, along with their trace IDs.
        </div>
      ) : (
        <div className="mt-5 space-y-3">
          {items.slice(0, 8).map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => onSelectItem(item)}
              className="w-full rounded-[20px] border border-[color:var(--color-border-light)] bg-[color:var(--color-bg)] p-4 text-left transition hover:border-[color:var(--color-brand)] hover:bg-[color:var(--color-brand-pale)]"
            >
              <div className="flex items-start justify-between gap-3">
                <p className="line-clamp-2 text-body-strong text-[color:var(--color-text)]">
                  {item.question}
                </p>
                <span className="text-caption text-[color:var(--color-text-secondary)]">
                  {formatTimestamp(item.createdAt)}
                </span>
              </div>
              <div className="mt-3 space-y-1">
                <p className="line-clamp-2 text-caption text-[color:var(--color-text-secondary)]">
                  {item.answer}
                </p>
                <p className="font-mono text-[11px] text-[color:var(--color-muted)]">
                  {item.traceId}
                </p>
              </div>
            </button>
          ))}
        </div>
      )}
    </motion.aside>
  );
}
