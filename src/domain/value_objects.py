"""
Domain value objects.

Rules:
- Immutable (frozen dataclasses).
- Self-validating via __post_init__.
- Zero framework imports.
- Equality by value, not identity.

NOTE on thresholds:
MAX_QUERY_LENGTH and MAX_TOP_K are domain invariants — hard limits on what
can be expressed as a query. They are NOT configurable operational policies.

Removed from this file (moved to application/policies.py):
- MINIMUM_RELEVANCE_SCORE  → RetrievalPolicy.min_relevance_score
- MINIMUM_SUFFICIENT_CHUNKS → RetrievalPolicy.min_sufficient_chunks
- RelevanceScore.is_above_threshold() → ContextSufficiencyEvaluator
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

MAX_QUERY_LENGTH: Final[int] = 2048
MAX_TOP_K: Final[int] = 20


@dataclass(frozen=True)
class RelevanceScore:
    value: float

    def __post_init__(self) -> None:
        if not (0.0 <= self.value <= 1.0):
            raise ValueError(f"RelevanceScore must be in [0, 1], got {self.value}")

    def __float__(self) -> float:
        return self.value


@dataclass(frozen=True)
class TokenCount:
    value: int

    def __post_init__(self) -> None:
        if self.value < 0:
            raise ValueError(f"TokenCount cannot be negative, got {self.value}")


@dataclass(frozen=True)
class ModelIdentifier:
    provider: str
    name: str

    def __str__(self) -> str:
        return f"{self.provider}/{self.name}"


@dataclass(frozen=True)
class ChunkPosition:
    document_id: str
    chunk_index: int
    start_char: int
    end_char: int
