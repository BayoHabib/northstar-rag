"""
API Schemas — Q&A endpoints.

Pydantic models for HTTP request/response serialization.
These are NOT domain entities. They exist at the API boundary only.

The mapping is:
    HTTP Request → Pydantic schema → Application DTO → Use case
    Use case → Application DTO → Pydantic schema → HTTP Response

This double mapping is intentional. It means:
- API schemas can add/remove/rename fields independently of use cases.
- Use cases never see Pydantic validators.
- Versioning the API (v2) is a schema concern, not a domain concern.
"""

from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field, field_validator


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------


class AnswerQuestionRequestSchema(BaseModel):
    question: str = Field(
        ...,
        min_length=1,
        max_length=2048,
        description="The user's question.",
        examples=["What are the main risks of transformer models?"],
    )
    session_id: Optional[str] = Field(
        None,
        description="Optional session identifier for conversation context.",
    )
    top_k: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Number of chunks to retrieve.",
    )

    @field_validator("question")
    @classmethod
    def strip_and_validate(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Question must not be empty after stripping whitespace.")
        return v


class StreamAnswerRequestSchema(BaseModel):
    question: str = Field(..., min_length=1, max_length=2048)
    session_id: Optional[str] = None
    top_k: int = Field(default=5, ge=1, le=20)


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------


class SourceReferenceSchema(BaseModel):
    source_id: str
    relevance_score: float = Field(ge=0.0, le=1.0)
    excerpt: str = Field(default="", description="First 200 chars of the chunk.")


class AnswerQuestionResponseSchema(BaseModel):
    answer_text: str
    trace_id: str = Field(description="Unique identifier for this interaction.")
    sources: list[SourceReferenceSchema] = Field(default_factory=list)
    model_identifier: str = Field(default="")

    model_config = {"json_schema_extra": {
        "example": {
            "answer_text": "Transformer models face risks including hallucination...",
            "trace_id": "550e8400-e29b-41d4-a716-446655440000",
            "sources": [{"source_id": "doc-001", "relevance_score": 0.87, "excerpt": "..."}],
            "model_identifier": "openai/gpt-4o",
        }
    }}


# ---------------------------------------------------------------------------
# Feedback schemas
# ---------------------------------------------------------------------------


class FeedbackRequestSchema(BaseModel):
    trace_id: str = Field(..., description="The trace_id from the answer response.")
    rating: int = Field(..., ge=1, le=5, description="Rating from 1 (worst) to 5 (best).")
    comment: Optional[str] = Field(None, max_length=1000)
    reviewer_id: Optional[str] = None


class FeedbackResponseSchema(BaseModel):
    trace_id: str
    accepted: bool
