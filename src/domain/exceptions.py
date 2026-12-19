"""
Domain exceptions.

Typed exceptions are part of the domain contract. Use cases raise them;
API adapters catch them and map to HTTP status codes.
The mapping from domain exception to HTTP response lives in the API layer,
never in the domain.
"""

from __future__ import annotations


class DomainError(Exception):
    """Base for all domain errors."""


# ---------------------------------------------------------------------------
# Query / Answer errors
# ---------------------------------------------------------------------------


class InsufficientContextError(DomainError):
    """
    Raised when the retriever returns context that does not meet the
    minimum relevance threshold defined in RetrievedContext.is_sufficient.
    This is a domain rule violation, not a technical failure.
    """


class GenerationError(DomainError):
    """
    Raised when the LLM port fails to generate an answer.
    Wraps infrastructure errors so the use case never sees SDK exceptions.
    """


class QueryValidationError(DomainError):
    """
    Raised when a Query cannot be constructed due to invalid input.
    Distinct from Pydantic validation errors, which live at the API boundary.
    """


# ---------------------------------------------------------------------------
# Ingestion errors
# ---------------------------------------------------------------------------


class IngestionError(DomainError):
    """Raised when document ingestion fails at any stage."""


class DocumentAlreadyExistsError(IngestionError):
    """
    Raised when an attempt is made to ingest a document that is already
    present in the document store, and the policy is to reject duplicates.
    """
    def __init__(self, source_uri: str) -> None:
        super().__init__(f"Document already ingested: {source_uri}")
        self.source_uri = source_uri


# ---------------------------------------------------------------------------
# Retrieval errors
# ---------------------------------------------------------------------------


class RetrievalError(DomainError):
    """Raised when the retriever port fails to return results."""


# ---------------------------------------------------------------------------
# Evaluation errors
# ---------------------------------------------------------------------------


class EvaluationError(DomainError):
    """Raised when the evaluation orchestrator encounters a failure."""


class TraceNotFoundError(DomainError):
    """Raised when a trace_id does not exist in the trace store."""
    def __init__(self, trace_id: str) -> None:
        super().__init__(f"Trace not found: {trace_id}")
        self.trace_id = trace_id
