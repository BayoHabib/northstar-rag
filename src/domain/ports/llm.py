"""
LLMPort — the contract any LLM adapter must satisfy.

model_identifier is required so streaming use cases can tag the aggregated
GeneratedAnswer with the correct model without coupling to the adapter type.
"""

from __future__ import annotations

from typing import AsyncIterator, Protocol, runtime_checkable

from domain.entities import GeneratedAnswer, Query, RetrievedContext
from domain.value_objects import ModelIdentifier


@runtime_checkable
class LLMPort(Protocol):
    @property
    def model_identifier(self) -> ModelIdentifier:
        """
        The model this adapter uses for generation.
        Required so streaming use cases can construct a GeneratedAnswer
        after aggregating chunks, without coupling to the concrete adapter.
        """
        ...

    async def generate(
        self,
        query: Query,
        context: RetrievedContext,
        trace_id: str,
    ) -> GeneratedAnswer: ...

    async def stream(
        self,
        query: Query,
        context: RetrievedContext,
        trace_id: str,
    ) -> AsyncIterator[str]: ...
