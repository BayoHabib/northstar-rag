"""
InMemoryTraceStore tests.

These tests serve double duty:
1. They validate the in-memory implementation.
2. They document the behavioral contract that all TraceStorePort
   implementations must satisfy — run these same tests against
   any new adapter (PostgresTraceStore, etc.) by parameterizing the fixture.
"""

from __future__ import annotations

import pytest


class TestInMemoryTraceStoreContract:
    """
    Port contract tests. Every TraceStorePort implementation must pass these.
    To test a new adapter: replace `in_memory_trace_store` fixture with yours.
    """

    @pytest.mark.asyncio
    async def test_save_and_load_round_trip(
        self, in_memory_trace_store, sample_answer
    ):
        await in_memory_trace_store.save(sample_answer)
        loaded = await in_memory_trace_store.load(sample_answer.trace_id)
        assert loaded.trace_id == sample_answer.trace_id
        assert loaded.text == sample_answer.text

    @pytest.mark.asyncio
    async def test_load_nonexistent_raises_trace_not_found(
        self, in_memory_trace_store
    ):
        from domain.exceptions import TraceNotFoundError
        with pytest.raises(TraceNotFoundError):
            await in_memory_trace_store.load("does-not-exist")

    @pytest.mark.asyncio
    async def test_list_traces_returns_most_recent_first(
        self, in_memory_trace_store, sample_query, sufficient_context
    ):
        from domain.entities import GeneratedAnswer
        from domain.value_objects import ModelIdentifier
        import asyncio

        model = ModelIdentifier(provider="openai", name="gpt-4o")

        a1 = GeneratedAnswer(
            text="First", query=sample_query, context=sufficient_context,
            model=model, trace_id="trace-first",
        )
        await asyncio.sleep(0.01)   # ensure distinct timestamps
        a2 = GeneratedAnswer(
            text="Second", query=sample_query, context=sufficient_context,
            model=model, trace_id="trace-second",
        )

        await in_memory_trace_store.save(a1)
        await in_memory_trace_store.save(a2)

        traces = await in_memory_trace_store.list_traces(limit=10)
        assert traces[0].trace_id == "trace-second"
        assert traces[1].trace_id == "trace-first"

    @pytest.mark.asyncio
    async def test_list_traces_filtered_by_session(
        self, in_memory_trace_store, sufficient_context
    ):
        from domain.entities import GeneratedAnswer, Query
        from domain.value_objects import ModelIdentifier

        model = ModelIdentifier(provider="openai", name="gpt-4o")

        q_a = Query(text="Q for session A", session_id="session-A")
        q_b = Query(text="Q for session B", session_id="session-B")

        a1 = GeneratedAnswer(
            text="A answer", query=q_a, context=sufficient_context,
            model=model, trace_id="trace-A",
        )
        a2 = GeneratedAnswer(
            text="B answer", query=q_b, context=sufficient_context,
            model=model, trace_id="trace-B",
        )

        await in_memory_trace_store.save(a1)
        await in_memory_trace_store.save(a2)

        session_a_traces = await in_memory_trace_store.list_traces(session_id="session-A")
        assert len(session_a_traces) == 1
        assert session_a_traces[0].trace_id == "trace-A"

    @pytest.mark.asyncio
    async def test_save_feedback_stored_by_trace_id(
        self, in_memory_trace_store
    ):
        from domain.entities import HumanFeedback

        feedback = HumanFeedback(
            trace_id="trace-for-feedback",
            rating=4,
            comment="Good but could be more concise.",
        )

        await in_memory_trace_store.save_feedback(feedback)

        stored = in_memory_trace_store._feedback.get("trace-for-feedback", [])
        assert len(stored) == 1
        assert stored[0].rating == 4

    @pytest.mark.asyncio
    async def test_list_traces_respects_limit_and_offset(
        self, in_memory_trace_store, sample_query, sufficient_context
    ):
        from domain.entities import GeneratedAnswer
        from domain.value_objects import ModelIdentifier

        model = ModelIdentifier(provider="openai", name="gpt-4o")
        for i in range(5):
            a = GeneratedAnswer(
                text=f"Answer {i}", query=sample_query, context=sufficient_context,
                model=model, trace_id=f"trace-{i:03d}",
            )
            await in_memory_trace_store.save(a)

        page1 = await in_memory_trace_store.list_traces(limit=2, offset=0)
        page2 = await in_memory_trace_store.list_traces(limit=2, offset=2)

        assert len(page1) == 2
        assert len(page2) == 2
        # Pages must not overlap
        ids1 = {t.trace_id for t in page1}
        ids2 = {t.trace_id for t in page2}
        assert ids1.isdisjoint(ids2)
