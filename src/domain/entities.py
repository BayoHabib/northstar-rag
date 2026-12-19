"""
Domain entities.

Rules:
- No framework imports.
- No infrastructure imports.
- No configurable policy thresholds (moved to application/policies.py).
- Entities carry identity, enforce structural invariants, and express
  stable domain concepts — not operational decisions.

Removed from RetrievedChunk:  is_relevant (policy decision)
Removed from RetrievedContext: is_sufficient, relevant_chunks (policy decisions)

as_text() and top_sources() now return ALL chunks — the caller (use case via
ContextSufficiencyEvaluator) decides which are relevant.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from domain.value_objects import (
    ChunkPosition,
    ModelIdentifier,
    RelevanceScore,
    TokenCount,
    MAX_QUERY_LENGTH,
)


def _new_id() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class Query:
    text: str
    id: str = field(default_factory=_new_id)
    session_id: Optional[str] = None
    created_at: datetime = field(default_factory=_utcnow)

    def __post_init__(self) -> None:
        if not self.text or not self.text.strip():
            raise ValueError("Query text must not be empty.")
        if len(self.text) > MAX_QUERY_LENGTH:
            raise ValueError(
                f"Query text exceeds maximum length of {MAX_QUERY_LENGTH} characters."
            )


@dataclass(frozen=True)
class Document:
    content: str
    source_uri: str
    id: str = field(default_factory=_new_id)
    metadata: dict = field(default_factory=dict)
    ingested_at: datetime = field(default_factory=_utcnow)


@dataclass(frozen=True)
class RetrievedChunk:
    """
    A chunk returned by the retriever for a specific query.

    Note: is_relevant is intentionally absent. Whether a chunk meets the
    relevance threshold is determined by ContextSufficiencyEvaluator
    (application/policies.py), not by the chunk itself.
    """
    content: str
    source_id: str
    relevance_score: RelevanceScore
    position: Optional[ChunkPosition] = None
    metadata: dict = field(default_factory=dict)


@dataclass
class RetrievedContext:
    """
    The full retrieval result for a given query.

    as_text() and top_sources() operate on ALL chunks.
    Filtering by relevance threshold is the responsibility of
    ContextSufficiencyEvaluator in the application layer.
    """
    query: Query
    chunks: list[RetrievedChunk]
    retrieved_at: datetime = field(default_factory=_utcnow)

    def as_text(self) -> str:
        """All retrieved chunks as a single context string."""
        return "\n\n---\n\n".join(c.content for c in self.chunks)

    def top_sources(self) -> list[str]:
        """All retrieved source IDs."""
        return [c.source_id for c in self.chunks]


@dataclass(frozen=True)
class GeneratedAnswer:
    text: str
    query: Query
    context: RetrievedContext
    model: ModelIdentifier
    trace_id: str
    prompt_tokens: Optional[TokenCount] = None
    completion_tokens: Optional[TokenCount] = None
    metadata: dict = field(default_factory=dict)
    created_at: datetime = field(default_factory=_utcnow)

    @property
    def total_tokens(self) -> Optional[TokenCount]:
        if self.prompt_tokens is None or self.completion_tokens is None:
            return None
        return TokenCount(self.prompt_tokens.value + self.completion_tokens.value)


@dataclass(frozen=True)
class IngestionRecord:
    document_id: str
    source_uri: str
    chunk_count: int
    ingested_at: datetime = field(default_factory=_utcnow)


@dataclass(frozen=True)
class HumanFeedback:
    trace_id: str
    rating: int
    comment: Optional[str] = None
    reviewer_id: Optional[str] = None
    submitted_at: datetime = field(default_factory=_utcnow)

    def __post_init__(self) -> None:
        if not (1 <= self.rating <= 5):
            raise ValueError(f"Rating must be between 1 and 5, got {self.rating}")
