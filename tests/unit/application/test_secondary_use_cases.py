"""
Unit tests for RetrieveChunksUseCase and SubmitFeedbackUseCase.

Refactor 5 impact on RetrieveChunksUseCase:
- ContextSufficiencyEvaluator injected.
- is_relevant in DTO computed by evaluator, not by chunk.is_relevant.
- is_sufficient in DTO computed by evaluator.is_sufficient().
"""

import pytest
from unittest.mock import AsyncMock

from application.dtos import RetrieveChunksRequest, SubmitFeedbackRequest
from application.policies import ContextSufficiencyEvaluator, RetrievalPolicy
from application.secondary_use_cases import RetrieveChunksUseCase, SubmitFeedbackUseCase
from domain.entities import Query, RetrievedChunk, RetrievedContext
from domain.events import HumanFeedbackReceived
from domain.value_objects import RelevanceScore


def _make_evaluator(threshold: float = 0.60):
    return ContextSufficiencyEvaluator(RetrievalPolicy(min_relevance_score=threshold))


def _make_context(scores: list[float]) -> RetrievedContext:
    query = Query(text="Test?")
    return RetrievedContext(
        query=query,
        chunks=[
            RetrievedChunk(
                content=f"chunk {i}",
                source_id=f"doc-{i}",
                relevance_score=RelevanceScore(s),
            )
            for i, s in enumerate(scores)
        ],
    )


class TestRetrieveChunksUseCase:
    @pytest.mark.asyncio
    async def test_is_sufficient_reflects_policy(self):
        retriever = AsyncMock()
        retriever.retrieve = AsyncMock(return_value=_make_context([0.85, 0.20]))

        uc = RetrieveChunksUseCase(
            retriever=retriever,
            sufficiency_evaluator=_make_evaluator(0.60),
        )
        result = await uc.execute(RetrieveChunksRequest(query_text="Q?", top_k=5))

        assert result.is_sufficient is True
        assert len(result.chunks) == 2

    @pytest.mark.asyncio
    async def test_is_relevant_flag_set_by_evaluator(self):
        retriever = AsyncMock()
        retriever.retrieve = AsyncMock(return_value=_make_context([0.85, 0.20]))

        uc = RetrieveChunksUseCase(
            retriever=retriever,
            sufficiency_evaluator=_make_evaluator(0.60),
        )
        result = await uc.execute(RetrieveChunksRequest(query_text="Q?"))

        relevant = [c for c in result.chunks if c.is_relevant]
        irrelevant = [c for c in result.chunks if not c.is_relevant]
        assert len(relevant) == 1
        assert len(irrelevant) == 1
        assert relevant[0].relevance_score == pytest.approx(0.85)

    @pytest.mark.asyncio
    async def test_insufficient_context_reflected_in_response(self):
        retriever = AsyncMock()
        retriever.retrieve = AsyncMock(return_value=_make_context([0.10, 0.20]))

        uc = RetrieveChunksUseCase(
            retriever=retriever,
            sufficiency_evaluator=_make_evaluator(0.60),
        )
        result = await uc.execute(RetrieveChunksRequest(query_text="obscure?"))

        assert result.is_sufficient is False
        assert all(not c.is_relevant for c in result.chunks)

    @pytest.mark.asyncio
    async def test_all_chunks_returned_regardless_of_relevance(self):
        """All chunks come back in the response — filtering is the caller's decision."""
        retriever = AsyncMock()
        retriever.retrieve = AsyncMock(return_value=_make_context([0.90, 0.05, 0.70]))

        uc = RetrieveChunksUseCase(
            retriever=retriever,
            sufficiency_evaluator=_make_evaluator(0.60),
        )
        result = await uc.execute(RetrieveChunksRequest(query_text="Q?"))

        assert len(result.chunks) == 3


class TestSubmitFeedbackUseCase:
    @pytest.mark.asyncio
    async def test_feedback_persisted_and_event_emitted(self):
        from infrastructure.persistence.in_memory_trace_store import InMemoryTraceStore
        from infrastructure.persistence.in_memory_event_bus import InMemoryEventBus

        trace_store = InMemoryTraceStore()
        event_bus = InMemoryEventBus(fire_and_forget=False)

        received = []
        async def capture(event):
            received.append(event)
        event_bus.subscribe(HumanFeedbackReceived, capture)

        uc = SubmitFeedbackUseCase(trace_store=trace_store, event_bus=event_bus)
        result = await uc.execute(SubmitFeedbackRequest(
            trace_id="trace-001", rating=5,
            comment="Accurate.", reviewer_id="reviewer-1",
        ))

        assert result.accepted is True
        assert result.trace_id == "trace-001"

        stored = trace_store._feedback.get("trace-001", [])
        assert len(stored) == 1
        assert stored[0].rating == 5

        assert len(received) == 1
        assert isinstance(received[0], HumanFeedbackReceived)
        assert received[0].rating == 5

    @pytest.mark.asyncio
    async def test_invalid_rating_raises_before_persistence(self):
        from infrastructure.persistence.in_memory_trace_store import InMemoryTraceStore
        from infrastructure.persistence.in_memory_event_bus import InMemoryEventBus

        trace_store = InMemoryTraceStore()
        event_bus = InMemoryEventBus(fire_and_forget=False)

        uc = SubmitFeedbackUseCase(trace_store=trace_store, event_bus=event_bus)

        with pytest.raises(ValueError, match="between 1 and 5"):
            await uc.execute(SubmitFeedbackRequest(trace_id="t", rating=0))

        assert trace_store._feedback == {}
