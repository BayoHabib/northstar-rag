"""
InMemoryTraceStore — development and test implementation of TraceStorePort.

In production, replace with PostgresTraceStore (adapts to the same port).
The application layer never knows which one is running.

This implementation is intentionally simple — no concurrency guards,
no persistence between restarts. Its purpose is to:
1. Make local development dependency-free.
2. Serve as the fast in-process store in unit/integration tests.
3. Document the expected behavior of the port contract through its implementation.
"""

from __future__ import annotations

import logging

from domain.entities import GeneratedAnswer, HumanFeedback
from domain.exceptions import TraceNotFoundError

logger = logging.getLogger(__name__)


class InMemoryTraceStore:
    """
    Stores GeneratedAnswer objects keyed by trace_id.
    Satisfies TraceStorePort structurally.
    """

    def __init__(self) -> None:
        self._answers: dict[str, GeneratedAnswer] = {}
        self._feedback: dict[str, list[HumanFeedback]] = {}

    async def save(self, answer: GeneratedAnswer) -> None:
        self._answers[answer.trace_id] = answer
        logger.debug("TraceStore: saved trace_id=%s", answer.trace_id)

    async def ping(self) -> None:
        return None

    async def load(self, trace_id: str) -> GeneratedAnswer:
        answer = self._answers.get(trace_id)
        if answer is None:
            raise TraceNotFoundError(trace_id)
        return answer

    async def save_feedback(self, feedback: HumanFeedback) -> None:
        self._feedback.setdefault(feedback.trace_id, []).append(feedback)
        logger.debug(
            "TraceStore: saved feedback for trace_id=%s rating=%d",
            feedback.trace_id, feedback.rating,
        )

    async def list_traces(
        self,
        limit: int = 50,
        offset: int = 0,
        session_id: str | None = None,
    ) -> list[GeneratedAnswer]:
        answers = list(self._answers.values())

        if session_id is not None:
            answers = [a for a in answers if a.query.session_id == session_id]

        # Sort by created_at descending (most recent first)
        answers.sort(key=lambda a: a.created_at, reverse=True)
        return answers[offset : offset + limit]

    @property
    def count(self) -> int:
        return len(self._answers)
