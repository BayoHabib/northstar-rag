"""
Application-layer retrieval policies.

These are NOT domain rules. They are configurable operational decisions
about what constitutes "sufficient" context for generation.

Kept in application/ (not domain/) because:
- They change based on product requirements and tuning.
- They depend on configurable thresholds, not stable structural invariants.
- Different deployments may use different thresholds.
- The domain describes what a score IS; the application decides what is GOOD ENOUGH.

Wired in config/container.py from config/settings.py values.
Injected into: AnswerQuestionUseCase, StreamAnswerUseCase, RetrieveChunksUseCase.
"""

from __future__ import annotations

from dataclasses import dataclass

from domain.entities import RetrievedChunk, RetrievedContext


@dataclass(frozen=True)
class RetrievalPolicy:
    """
    Configurable sufficiency thresholds for retrieval.
    Built from settings in container.py, injected into use cases.
    """
    min_relevance_score: float = 0.60
    min_sufficient_chunks: int = 1

    def __post_init__(self) -> None:
        if not (0.0 <= self.min_relevance_score <= 1.0):
            raise ValueError(
                f"min_relevance_score must be in [0, 1], got {self.min_relevance_score}"
            )
        if self.min_sufficient_chunks < 1:
            raise ValueError(
                f"min_sufficient_chunks must be >= 1, got {self.min_sufficient_chunks}"
            )


class ContextSufficiencyEvaluator:
    """
    Evaluates whether a RetrievedContext meets the configured policy
    for proceeding with generation.

    Injected into use cases as a plain dependency — no port needed
    because this is pure application logic with no external I/O.

    Usage:
        evaluator = ContextSufficiencyEvaluator(RetrievalPolicy(min_relevance_score=0.65))
        if not evaluator.is_sufficient(context):
            raise InsufficientContextError(...)
        sources = evaluator.relevant_chunks(context)
    """

    def __init__(self, policy: RetrievalPolicy) -> None:
        self._policy = policy

    def is_sufficient(self, context: RetrievedContext) -> bool:
        return len(self.relevant_chunks(context)) >= self._policy.min_sufficient_chunks

    def relevant_chunks(self, context: RetrievedContext) -> list[RetrievedChunk]:
        return [
            c for c in context.chunks
            if float(c.relevance_score) >= self._policy.min_relevance_score
        ]

    def filtered_context_text(self, context: RetrievedContext) -> str:
        """Context text using only chunks that pass the relevance threshold."""
        return "\n\n---\n\n".join(c.content for c in self.relevant_chunks(context))

    @property
    def policy(self) -> RetrievalPolicy:
        return self._policy
