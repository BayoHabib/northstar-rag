"""
API Schemas — ingestion and evaluation endpoints.
"""

from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Ingestion
# ---------------------------------------------------------------------------


class IngestDocumentRequestSchema(BaseModel):
    content: str = Field(..., min_length=1, description="Full text of the document.")
    source_uri: str = Field(
        ...,
        description="Unique URI identifying the source (e.g. 'file://report.pdf', 'https://...').",
    )
    metadata: dict = Field(default_factory=dict, description="Arbitrary metadata key/values.")


class IngestDocumentResponseSchema(BaseModel):
    document_id: str
    source_uri: str
    chunk_count: int


# ---------------------------------------------------------------------------
# Retrieval (debug/eval endpoint)
# ---------------------------------------------------------------------------


class RetrieveChunksRequestSchema(BaseModel):
    query_text: str = Field(..., min_length=1, max_length=2048)
    top_k: int = Field(default=5, ge=1, le=20)


class RetrievedChunkSchema(BaseModel):
    content: str
    source_id: str
    relevance_score: float
    is_relevant: bool


class RetrieveChunksResponseSchema(BaseModel):
    query_id: str
    is_sufficient: bool
    chunks: list[RetrievedChunkSchema]


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------


class BatchEvalRequestSchema(BaseModel):
    dataset_id: str = Field(..., description="ID of the dataset to evaluate against.")
    max_concurrency: int = Field(default=4, ge=1, le=16)
    sample_size: Optional[int] = Field(None, ge=1, description="Evaluate only N random cases.")


class BatchEvalResponseSchema(BaseModel):
    job_id: str
    dataset_name: str
    total_cases: int
    completed: int
    failed: int
    average_scores: dict[str, float]
    passed_quality_gate: bool


class DatasetSummarySchema(BaseModel):
    id: str
    name: str
    version: str
    case_count: int
