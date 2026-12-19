"""
Application-layer DTOs (Data Transfer Objects).

These are the input/output types of use cases. They are NOT Pydantic models —
they are plain dataclasses. Pydantic lives at the API boundary.

The API layer maps Pydantic request schemas → these DTOs → use case.
The use case maps domain objects → these DTOs → API response schemas.

This two-step mapping is deliberate:
- It insulates the use case from HTTP concerns.
- It insulates the domain from serialization concerns.
- The DTO is the stable contract between layers; schemas can evolve
  independently on either side.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


# ---------------------------------------------------------------------------
# Answer Question
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AnswerQuestionRequest:
    question: str
    session_id: Optional[str] = None
    top_k: int = 5


@dataclass(frozen=True)
class SourceReference:
    source_id: str
    relevance_score: float
    excerpt: str = ""


@dataclass(frozen=True)
class AnswerQuestionResponse:
    answer_text: str
    trace_id: str
    sources: list[SourceReference] = field(default_factory=list)
    model_identifier: str = ""
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None


# ---------------------------------------------------------------------------
# Stream Answer (same input, different output shape)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StreamAnswerRequest:
    question: str
    session_id: Optional[str] = None
    top_k: int = 5


# ---------------------------------------------------------------------------
# Ingest Document
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class IngestDocumentRequest:
    content: str
    source_uri: str
    metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class IngestDocumentResponse:
    document_id: str
    source_uri: str
    chunk_count: int


# ---------------------------------------------------------------------------
# Retrieve Chunks (headless use case for testing retrieval in isolation)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RetrieveChunksRequest:
    query_text: str
    top_k: int = 5


@dataclass(frozen=True)
class RetrievedChunkDTO:
    content: str
    source_id: str
    relevance_score: float
    is_relevant: bool


@dataclass(frozen=True)
class RetrieveChunksResponse:
    chunks: list[RetrievedChunkDTO]
    is_sufficient: bool
    query_id: str


# ---------------------------------------------------------------------------
# Human Feedback
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SubmitFeedbackRequest:
    trace_id: str
    rating: int            # 1–5
    comment: Optional[str] = None
    reviewer_id: Optional[str] = None


@dataclass(frozen=True)
class SubmitFeedbackResponse:
    trace_id: str
    accepted: bool
