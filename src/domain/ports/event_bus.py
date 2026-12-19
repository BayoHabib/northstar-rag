"""
EventBusPort and TraceStorePort.

Co-located because both are observability infrastructure contracts
that the use cases need together.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities import GeneratedAnswer, HumanFeedback
from domain.events import DomainEvent


@runtime_checkable
class TraceStorePort(Protocol):
    async def save(self, answer: GeneratedAnswer) -> None: ...
    async def load(self, trace_id: str) -> GeneratedAnswer: ...
    async def save_feedback(self, feedback: HumanFeedback) -> None: ...
    async def list_traces(
        self,
        limit: int = 50,
        offset: int = 0,
        session_id: str | None = None,
    ) -> list[GeneratedAnswer]: ...


@runtime_checkable
class EventBusPort(Protocol):
    async def publish(self, event: DomainEvent) -> None: ...
