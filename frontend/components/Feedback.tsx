"use client";

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { submitFeedback } from "@/lib/api";

interface FeedbackProps {
  traceId: string;
  onSubmitted: () => void;
}

export function Feedback({ traceId, onSubmitted }: FeedbackProps) {
  const [selectedRating, setSelectedRating] = useState<number | null>(null);
  const [comment, setComment] = useState("");

  const mutation = useMutation({
    mutationFn: (rating: number) =>
      submitFeedback({
        trace_id: traceId,
        rating,
        comment: comment || undefined,
      }),
    onSuccess: () => {
      onSubmitted();
    },
  });

  const handleFeedbackChoice = (rating: number) => {
    setSelectedRating(rating);
  };

  const handleSubmit = () => {
    if (selectedRating === null) {
      return;
    }

    mutation.mutate(selectedRating);
  };

  return (
    <div className="rounded-[24px] border border-[color:var(--color-border)] bg-[color:var(--color-surface)] p-6 shadow-[var(--shadow-md)]">
      <p className="mb-4 text-h4 text-[color:var(--color-text)]">Was this helpful?</p>

      <div className="space-y-4">
        <div className="flex gap-3">
          <button
            data-testid="feedback-helpful"
            type="button"
            onClick={() => handleFeedbackChoice(5)}
            disabled={mutation.isPending}
            className={`rounded-full px-6 py-3 text-body-strong transition-colors ${
              selectedRating === 5
                ? "bg-[color:var(--color-success)] text-white"
                : "bg-[color:var(--color-bg)] text-[color:var(--color-text)] hover:bg-[color:var(--color-success-light)]"
            } disabled:cursor-not-allowed disabled:bg-[color:var(--color-muted)] disabled:text-white`}
          >
            Yes
          </button>

          <button
            data-testid="feedback-unhelpful"
            type="button"
            onClick={() => handleFeedbackChoice(1)}
            disabled={mutation.isPending}
            className={`rounded-full px-6 py-3 text-body-strong transition-colors ${
              selectedRating === 1
                ? "bg-[color:var(--color-error)] text-white"
                : "bg-[color:var(--color-bg)] text-[color:var(--color-text)] hover:bg-[color:var(--color-error-light)]"
            } disabled:cursor-not-allowed disabled:bg-[color:var(--color-muted)] disabled:text-white`}
          >
            No
          </button>
        </div>

        {selectedRating !== null && (
          <div className="space-y-3">
            <label className="block">
              <span className="mb-2 block text-body-strong text-[color:var(--color-text)]">
                Additional comment (optional)
              </span>
              <textarea
                data-testid="feedback-comment"
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                disabled={mutation.isPending}
                maxLength={500}
                rows={3}
                placeholder="Tell us what could be improved..."
                className="w-full rounded-[16px] border border-[color:var(--color-border)] bg-white px-3 py-3 text-body text-[color:var(--color-text)] outline-none transition placeholder:text-[color:var(--color-muted)] focus:border-[color:var(--color-brand)] focus:shadow-[var(--focus-ring)] disabled:bg-[color:var(--color-bg)]"
              />
              <span className="mt-1 block text-caption text-[color:var(--color-text-secondary)]">
                {comment.length}/500
              </span>
            </label>

            <button
              data-testid="feedback-submit"
              type="button"
              onClick={handleSubmit}
              disabled={mutation.isPending}
              className="w-full rounded-full bg-[color:var(--color-brand)] px-4 py-3 text-body-strong text-white transition hover:bg-[color:var(--color-brand-strong)] disabled:cursor-not-allowed disabled:bg-[color:var(--color-muted)]"
            >
              {mutation.isPending ? "Submitting..." : "Submit Feedback"}
            </button>
          </div>
        )}
      </div>

      {mutation.isError && (
        <p className="mt-4 text-body text-[color:var(--color-error)]">
          Failed to submit feedback. Please try again.
        </p>
      )}
    </div>
  );
}
