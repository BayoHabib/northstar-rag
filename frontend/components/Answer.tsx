"use client";

interface AnswerProps {
  answer: string;
  sources: Array<{
    sourceId: string;
    relevanceScore: number;
    excerpt: string;
  }>;
  traceId: string;
  modelIdentifier?: string;
}

export function Answer({ answer, sources, traceId, modelIdentifier }: AnswerProps) {
  return (
    <div className="space-y-6">
      <div className="rounded-[24px] border border-[color:var(--color-border)] bg-[color:var(--color-surface)] p-6 shadow-[var(--shadow-md)]">
        <p className="text-body leading-relaxed text-[color:var(--color-text)]" data-testid="answer-text">
          {answer}
        </p>
      </div>

      {sources.length > 0 && (
        <div className="rounded-[24px] border border-[color:var(--color-border)] bg-[color:var(--color-surface)] p-6 shadow-[var(--shadow-md)]">
          <h3 className="text-h4 mb-4 text-[color:var(--color-text)]">Sources</h3>
          <div className="space-y-2">
            {sources.map((source, idx) => (
              <div
                key={`${source.sourceId}-${idx}`}
                data-testid="answer-source-item"
                className="space-y-2 rounded-[18px] border border-[color:var(--color-border-light)] bg-[color:var(--color-bg)] p-4 transition hover:border-[color:var(--color-brand)] hover:bg-[color:var(--color-brand-pale)]"
              >
                <div className="flex items-center justify-between gap-3">
                  <span className="min-w-fit text-caption-strong text-[color:var(--color-text-secondary)]">
                    Source {idx + 1}: {source.sourceId}
                  </span>
                  <span className="text-caption text-[color:var(--color-text-secondary)]">
                    Relevance {(source.relevanceScore * 100).toFixed(0)}%
                  </span>
                </div>
                <p className="text-body text-[color:var(--color-text)] leading-relaxed">
                  {source.excerpt}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="space-y-1 text-center text-caption text-[color:var(--color-text-secondary)]">
        <span className="block" data-testid="answer-trace-id">
          Trace ID: {traceId}
        </span>
        {modelIdentifier ? <span className="block">Model: {modelIdentifier}</span> : null}
      </div>
    </div>
  );
}
