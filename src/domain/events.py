"""
Domain events.

Events represent things that happened. They are facts, immutable.

QuestionAnswered — Task 5 (optional cleanup applied):
  Carries trace_id (store lookup key) and query_text (log readability).
  session_id removed: unused by any current subscriber and recoverable
  from the persisted trace if ever needed.

  Fields present:  trace_id, query_text
  Fields absent:   session_id, answer_text, source_ids, model_identifier

  Rule: if you need more than trace_id + query_text, load the trace from
  TraceStorePort. The trace is the single source of truth.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class DomainEvent:
    """Base class for all domain events."""
    occurred_at: datetime = field(default_factory=_utcnow)
    event_id: str = field(default_factory=lambda: __import__("uuid").uuid4().__str__())


@dataclass(frozen=True)
class QuestionAnswered(DomainEvent):
    """
    Emitted after AnswerQuestionUseCase (or StreamAnswerUseCase) successfully
    saves a complete GeneratedAnswer trace.

    Lightweight by design. Subscribers that need full answer data MUST load
    it from TraceStorePort using trace_id.

    query_text is retained for log readability — it lets operators filter
    logs by question without a trace store round-trip.
    """
    trace_id: str = ""
    query_text: str = ""


@dataclass(frozen=True)
class DocumentIngested(DomainEvent):
    """Emitted after a document is fully chunked and indexed."""
    document_id: str = ""
    source_uri: str = ""
    chunk_count: int = 0


@dataclass(frozen=True)
class EvaluationCompleted(DomainEvent):
    """Emitted when the evaluation orchestrator finishes scoring a case."""
    trace_id: str = ""
    scores: dict[str, float] = field(default_factory=dict)
    passed_quality_gate: bool = True


@dataclass(frozen=True)
class HumanFeedbackReceived(DomainEvent):
    """Emitted when a user submits explicit feedback on an answer."""
    trace_id: str = ""
    rating: int = 0
    reviewer_id: str | None = None
