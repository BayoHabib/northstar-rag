"""
Unit tests for StreamAnswerUseCase.

Task 1+5 fixes:
- QuestionAnswered assertions use current contract (trace_id + query_text only).
- session_id regression guard added.
- test_event_is_lightweight verifies no session_id on event.
"""

import pytest
from unittest.mock import AsyncMock, MagicMock

from application.secondary_use_cases import StreamAnswerUseCase
from application.dtos import StreamAnswerRequest
from application.policies import ContextSufficiencyEvaluator, RetrievalPolicy
from domain.entities import GeneratedAnswer, Query, RetrievedChunk, RetrievedContext
from domain.events import QuestionAnswered
from domain.exceptions import InsufficientContextError
from domain.value_objects import ModelIdentifier, RelevanceScore


def _make_evaluator(threshold: float = 0.60):
    return ContextSufficiencyEvaluator(RetrievalPolicy(min_relevance_score=threshold))


def _make_context(sufficient: bool = True):
    q = Query(text="Test question?")
    score = 0.85 if sufficient else 0.10
    return RetrievedContext(
        query=q,
        chunks=[RetrievedChunk(
            content="Some context.",
            source_id="doc-1",
            relevance_score=RelevanceScore(score),
        )],
    )


def _make_llm(chunks=("Hello", " world"), model_name: str = "gpt-4o"):
    async def fake_stream(query, context, trace_id):
        async def _gen():
            for c in chunks:
                yield c
        return _gen()

    llm = MagicMock()
    llm.stream = fake_stream
    llm.model_identifier = ModelIdentifier(provider="openai", name=model_name)
    return llm


def _build_use_case(retriever=None, llm=None, trace_store=None,
                    event_bus=None, evaluator=None, sufficient=True,
                    trace_metadata=None):
    r = retriever or AsyncMock()
    if retriever is None:
        r.retrieve = AsyncMock(return_value=_make_context(sufficient=sufficient))
    return StreamAnswerUseCase(
        retriever=r,
        llm=llm or _make_llm(),
        trace_store=trace_store or AsyncMock(),
        event_bus=event_bus or AsyncMock(),
        sufficiency_evaluator=evaluator or _make_evaluator(),
        trace_metadata=trace_metadata,
    )


class TestStreamAnswerSuccess:
    @pytest.mark.asyncio
    async def test_yields_all_chunks_in_order(self):
        uc = _build_use_case(llm=_make_llm(chunks=["Hello", " ", "world"]))
        gen = await uc.execute(StreamAnswerRequest(question="Test?"))
        result = []
        async for chunk in gen:
            result.append(chunk)
        assert "".join(result) == "Hello world"

    @pytest.mark.asyncio
    async def test_trace_saved_with_aggregated_text(self):
        trace_store = AsyncMock()
        uc = _build_use_case(llm=_make_llm(chunks=["A", "B", "C"]), trace_store=trace_store)
        gen = await uc.execute(StreamAnswerRequest(question="Test?"))
        async for _ in gen:
            pass

        trace_store.save.assert_called_once()
        saved: GeneratedAnswer = trace_store.save.call_args[0][0]
        assert saved.text == "ABC"

    @pytest.mark.asyncio
    async def test_trace_saved_with_correct_model(self):
        trace_store = AsyncMock()
        uc = _build_use_case(
            llm=_make_llm(model_name="claude-3-5-sonnet-20241022"),
            trace_store=trace_store,
        )
        gen = await uc.execute(StreamAnswerRequest(question="Test?"))
        async for _ in gen:
            pass

        saved: GeneratedAnswer = trace_store.save.call_args[0][0]
        assert saved.model.name == "claude-3-5-sonnet-20241022"

    @pytest.mark.asyncio
    async def test_event_published_after_trace_saved(self):
        """Strict ordering: save must precede publish."""
        call_order = []
        trace_store = AsyncMock()
        event_bus = AsyncMock()

        async def record_save(answer):
            call_order.append("save")

        async def record_publish(event):
            call_order.append("publish")

        trace_store.save.side_effect = record_save
        event_bus.publish.side_effect = record_publish

        uc = _build_use_case(trace_store=trace_store, event_bus=event_bus)
        gen = await uc.execute(StreamAnswerRequest(question="Test?"))
        async for _ in gen:
            pass

        assert call_order == ["save", "publish"]

    @pytest.mark.asyncio
    async def test_event_is_lightweight(self):
        """
        QuestionAnswered must carry only trace_id + query_text.
        session_id and answer content must NOT appear on the event.
        Regression guard against event bloat.
        """
        event_bus = AsyncMock()
        uc = _build_use_case(event_bus=event_bus)
        gen = await uc.execute(
            StreamAnswerRequest(question="Test?", session_id="s-99")
        )
        async for _ in gen:
            pass

        event = event_bus.publish.call_args[0][0]
        assert isinstance(event, QuestionAnswered)

        # Positive assertions:
        assert event.trace_id
        assert event.query_text == "Test?"

        # Negative assertions — regression guards:
        assert not hasattr(event, "answer_text")
        assert not hasattr(event, "source_ids")
        assert not hasattr(event, "session_id")   # Task 5: removed from event

    @pytest.mark.asyncio
    async def test_trace_id_matches_between_save_and_event(self):
        trace_store = AsyncMock()
        event_bus = AsyncMock()
        uc = _build_use_case(trace_store=trace_store, event_bus=event_bus)
        gen = await uc.execute(StreamAnswerRequest(question="Test?"))
        async for _ in gen:
            pass

        saved_trace_id = trace_store.save.call_args[0][0].trace_id
        event_trace_id = event_bus.publish.call_args[0][0].trace_id
        assert saved_trace_id == event_trace_id

    @pytest.mark.asyncio
    async def test_session_id_preserved_in_trace_not_in_event(self):
        """session_id flows to the Query and trace, but not to the event."""
        trace_store = AsyncMock()
        event_bus = AsyncMock()
        uc = _build_use_case(trace_store=trace_store, event_bus=event_bus)

        gen = await uc.execute(
            StreamAnswerRequest(question="Test?", session_id="sess-99")
        )
        async for _ in gen:
            pass

        saved: GeneratedAnswer = trace_store.save.call_args[0][0]
        # session_id is in the trace:
        assert saved.query.session_id == "sess-99"

        # session_id is NOT in the event:
        event = event_bus.publish.call_args[0][0]
        assert not hasattr(event, "session_id")

    @pytest.mark.asyncio
    async def test_profile_metadata_saved_in_trace_not_event(self):
        trace_store = AsyncMock()
        event_bus = AsyncMock()
        uc = _build_use_case(
            trace_store=trace_store,
            event_bus=event_bus,
            trace_metadata={"assistant_profile": "knowledge_assistant"},
        )

        gen = await uc.execute(StreamAnswerRequest(question="Test?"))
        async for _ in gen:
            pass

        saved: GeneratedAnswer = trace_store.save.call_args[0][0]
        assert saved.metadata["assistant_profile"] == "knowledge_assistant"

        event = event_bus.publish.call_args[0][0]
        assert not hasattr(event, "assistant_profile")


class TestStreamAnswerFailure:
    @pytest.mark.asyncio
    async def test_insufficient_context_raises_before_stream(self):
        retriever = AsyncMock()
        retriever.retrieve = AsyncMock(return_value=_make_context(sufficient=False))
        trace_store = AsyncMock()
        event_bus = AsyncMock()

        uc = StreamAnswerUseCase(
            retriever=retriever,
            llm=_make_llm(),
            trace_store=trace_store,
            event_bus=event_bus,
            sufficiency_evaluator=_make_evaluator(),
        )

        with pytest.raises(InsufficientContextError):
            await uc.execute(StreamAnswerRequest(question="Test?"))

        trace_store.save.assert_not_called()
        event_bus.publish.assert_not_called()

    @pytest.mark.asyncio
    async def test_stream_error_mid_way_no_trace_no_event(self):
        """If LLM stream raises, neither trace nor event must be produced."""
        async def failing_stream(query, context, trace_id):
            async def _gen():
                yield "partial"
                raise RuntimeError("LLM connection dropped")
            return _gen()

        llm = MagicMock()
        llm.stream = failing_stream
        llm.model_identifier = ModelIdentifier(provider="openai", name="gpt-4o")

        trace_store = AsyncMock()
        event_bus = AsyncMock()
        uc = _build_use_case(llm=llm, trace_store=trace_store, event_bus=event_bus)

        gen = await uc.execute(StreamAnswerRequest(question="Test?"))
        with pytest.raises(RuntimeError, match="connection dropped"):
            async for _ in gen:
                pass

        trace_store.save.assert_not_called()
        event_bus.publish.assert_not_called()

    @pytest.mark.asyncio
    async def test_trace_store_failure_prevents_event(self):
        """If trace_store.save fails, QuestionAnswered must not be published."""
        trace_store = AsyncMock()
        event_bus = AsyncMock()
        trace_store.save = AsyncMock(side_effect=RuntimeError("DB down"))

        uc = _build_use_case(trace_store=trace_store, event_bus=event_bus)
        gen = await uc.execute(StreamAnswerRequest(question="Test?"))

        with pytest.raises(RuntimeError, match="DB down"):
            async for _ in gen:
                pass

        event_bus.publish.assert_not_called()
