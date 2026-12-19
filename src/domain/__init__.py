"""
Domain layer public interface.

Import from here, not from submodules, to keep consumers
insulated from internal reorganization.
"""

from domain.entities import (
    Document,
    GeneratedAnswer,
    HumanFeedback,
    IngestionRecord,
    Query,
    RetrievedChunk,
    RetrievedContext,
)
from domain.events import (
    DocumentIngested,
    DomainEvent,
    EvaluationCompleted,
    HumanFeedbackReceived,
    QuestionAnswered,
)
from domain.exceptions import (
    DocumentAlreadyExistsError,
    DomainError,
    EvaluationError,
    GenerationError,
    IngestionError,
    InsufficientContextError,
    QueryValidationError,
    RetrievalError,
    TraceNotFoundError,
)
from domain.value_objects import (
    ChunkPosition,
    ModelIdentifier,
    RelevanceScore,
    TokenCount,
)

__all__ = [
    # Entities
    "Document", "GeneratedAnswer", "HumanFeedback",
    "IngestionRecord", "Query", "RetrievedChunk", "RetrievedContext",
    # Events
    "DomainEvent", "QuestionAnswered", "DocumentIngested",
    "EvaluationCompleted", "HumanFeedbackReceived",
    # Exceptions
    "DomainError", "InsufficientContextError", "GenerationError",
    "QueryValidationError", "IngestionError", "DocumentAlreadyExistsError",
    "RetrievalError", "EvaluationError", "TraceNotFoundError",
    # Value Objects
    "RelevanceScore", "TokenCount", "ModelIdentifier", "ChunkPosition",
]
