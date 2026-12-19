"""
Unit tests for AnswerQuestionUseCase.

Task 1+5 fixes:
- QuestionAnswered assertions use current contract (trace_id + query_text only).
- session_id regression guard added (must NOT be on event).
- ContextSufficiencyEvaluator injected via _build_use_case helper.
"""

import pytest
from unittest.mock import AsyncMock, MagicMock

from application.answer_question import AnswerQuestionUseCase
from application.dtos import AnswerQuestionRequest
from application.policies import ContextSufficiencyEvaluator, RetrievalPolicy
from domain.entities import GeneratedAnswer, Query, RetrievedChunk, RetrievedContext
from domain.events import QuestionAnswered
from domain.exceptions import InsufficientContextError, GenerationError
from domain.value_objects import ModelIdentifier, RelevanceScore, TokenCount


def _make_evaluator(threshold: float = 0.60, min_chunks: int = 1):
    return ContextSufficiencyEvaluator(
        RetrievalPolicy(min_relevance_score=threshold, min_sufficient_chunks=min_chunks)
    )


def _make_context(scores: list[float], query: Query = None) -> RetrievedContext:
    q = query or Query(text="Test?")
    return RetrievedContext(
        query=q,
        chunks=[
            RetrievedChunk(
                content=f"Content {s}",
                source_id=f"doc-{i}",
                relevance_score=RelevanceScore(s),
            )
            for i, s in enumerate(scores)
        ],
    )


def _make_answer(query, context, trace_id):
    return GeneratedAnswer(
        text="Paris is the capital of France.",
        query=query,
        context=context,
        model=ModelIdentifier(provider="openai", name="gpt-4o"),
        trace_id=trace_id,
        prompt_tokens=TokenCount(120),
        completion_tokens=TokenCount(30),
    )


def _build_use_case(
    retriever=None,
    llm=None,
    trace_store=None,
    event_bus=None,
    evaluator=None,
    trace_metadata=None,
):
    return AnswerQuestionUseCase(
        retriever=retriever or AsyncMock(),
        llm=llm or AsyncMock(),
        trace_store=trace_store or AsyncMock(),
        event_bus=event_bus or AsyncMock(),
        sufficiency_evaluator=evaluator or _make_evaluator(),
        trace_metadata=trace_metadata,
    )


class TestAnswerQuestionHappyPath:
    @pytest.mark.asyncio
    async def test_returns_answer_with_trace_id(self):
        retriever = AsyncMock()
        llm = AsyncMock()

        async def fake_retrieve(query, top_k=5):
            return _make_context([0.88], query)

        async def fake_generate(query, context, trace_id):
            return _make_answer(query, context, trace_id)

        retriever.retrieve.side_effect = fake_retrieve
        llm.generate.side_effect = fake_generate

        uc = _build_use_case(retriever=retriever, llm=llm)
        result = await uc.execute(AnswerQuestionRequest(question="What is the capital of France?"))

        assert result.answer_text == "Paris is the capital of France."
        assert result.trace_id
        assert len(result.sources) == 1
        assert result.sources[0].source_id == "doc-0"

    @pytest.mark.asyncio
    async def test_trace_saved_exactly_once(self):
        retriever = AsyncMock()
        llm = AsyncMock()
        trace_store = AsyncMock()

        async def fake_retrieve(query, top_k=5):
            return _make_context([0.88], query)

        async def fake_generate(query, context, trace_id):
            return _make_answer(query, context, trace_id)

        retriever.retrieve.side_effect = fake_retrieve
        llm.generate.side_effect = fake_generate

        uc = _build_use_case(retriever=retriever, llm=llm, trace_store=trace_store)
        result = await uc.execute(AnswerQuestionRequest(question="Test?"))

        trace_store.save.assert_called_once()
        saved = trace_store.save.call_args[0][0]
        assert saved.trace_id == result.trace_id

    @pytest.mark.asyncio
    async def test_event_is_lightweight(self):
        """
        QuestionAnswered must carry only trace_id + query_text.
        session_id and answer content must NOT appear on the event.
        This test is a regression guard against event bloat.
        """
        retriever = AsyncMock()
        llm = AsyncMock()
        event_bus = AsyncMock()

        async def fake_retrieve(query, top_k=5):
            return _make_context([0.88], query)

        async def fake_generate(query, context, trace_id):
            return _make_answer(query, context, trace_id)

        retriever.retrieve.side_effect = fake_retrieve
        llm.generate.side_effect = fake_generate

        uc = _build_use_case(retriever=retriever, llm=llm, event_bus=event_bus)
        result = await uc.execute(
            AnswerQuestionRequest(question="What is X?", session_id="s-1")
        )

        event_bus.publish.assert_called_once()
        event = event_bus.publish.call_args[0][0]
        assert isinstance(event, QuestionAnswered)

        # Positive assertions — what must be present:
        assert event.trace_id == result.trace_id
        assert event.query_text == "What is X?"

        # Negative assertions — regression guards against event bloat:
        assert not hasattr(event, "answer_text")
        assert not hasattr(event, "source_ids")
        assert not hasattr(event, "model_identifier")
        assert not hasattr(event, "session_id")   # Task 5: session_id removed from event

    @pytest.mark.asyncio
    async def test_sources_built_from_relevant_chunks_only(self):
        retriever = AsyncMock()
        llm = AsyncMock()

        async def fake_retrieve(query, top_k=5):
            return _make_context([0.90, 0.10], query)

        async def fake_generate(query, context, trace_id):
            return _make_answer(query, context, trace_id)

        retriever.retrieve.side_effect = fake_retrieve
        llm.generate.side_effect = fake_generate

        uc = _build_use_case(
            retriever=retriever, llm=llm, evaluator=_make_evaluator(0.60)
        )
        result = await uc.execute(AnswerQuestionRequest(question="Test?"))

        assert len(result.sources) == 1
        assert result.sources[0].source_id == "doc-0"

    @pytest.mark.asyncio
    async def test_session_id_preserved_in_query_not_in_event(self):
        """
        session_id is forwarded to the Query entity (and thus to the trace)
        but must not appear on the QuestionAnswered event.
        """
        retriever = AsyncMock()
        llm = AsyncMock()
        event_bus = AsyncMock()
        captured_query = {}

        async def fake_retrieve(query, top_k=5):
            captured_query["q"] = query
            return _make_context([0.88], query)

        async def fake_generate(query, context, trace_id):
            return _make_answer(query, context, trace_id)

        retriever.retrieve.side_effect = fake_retrieve
        llm.generate.side_effect = fake_generate

        uc = _build_use_case(retriever=retriever, llm=llm, event_bus=event_bus)
        await uc.execute(AnswerQuestionRequest(question="Test?", session_id="sess-42"))

        # session_id is on the Query (and therefore the trace):
        assert captured_query["q"].session_id == "sess-42"

        # session_id is NOT on the event:
        event = event_bus.publish.call_args[0][0]
        assert not hasattr(event, "session_id")

    @pytest.mark.asyncio
    async def test_profile_metadata_saved_in_trace_not_event(self):
        retriever = AsyncMock()
        llm = AsyncMock()
        trace_store = AsyncMock()
        event_bus = AsyncMock()

        async def fake_retrieve(query, top_k=5):
            return _make_context([0.88], query)

        async def fake_generate(query, context, trace_id):
            return _make_answer(query, context, trace_id)

        retriever.retrieve.side_effect = fake_retrieve
        llm.generate.side_effect = fake_generate

        uc = _build_use_case(
            retriever=retriever,
            llm=llm,
            trace_store=trace_store,
            event_bus=event_bus,
            trace_metadata={"assistant_profile": "support_assistant"},
        )
        await uc.execute(AnswerQuestionRequest(question="Test?"))

        saved = trace_store.save.call_args[0][0]
        assert saved.metadata["assistant_profile"] == "support_assistant"

        event = event_bus.publish.call_args[0][0]
        assert not hasattr(event, "assistant_profile")


class TestAnswerQuestionInsufficientContext:
    @pytest.mark.asyncio
    async def test_raises_when_no_relevant_chunks(self):
        retriever = AsyncMock()

        async def fake_retrieve(query, top_k=5):
            return _make_context([0.10, 0.20], query)

        retriever.retrieve.side_effect = fake_retrieve
        uc = _build_use_case(retriever=retriever)

        with pytest.raises(InsufficientContextError):
            await uc.execute(AnswerQuestionRequest(question="Test?"))

    @pytest.mark.asyncio
    async def test_llm_not_called_when_insufficient(self):
        retriever = AsyncMock()
        llm = AsyncMock()

        async def fake_retrieve(query, top_k=5):
            return _make_context([0.10], query)

        retriever.retrieve.side_effect = fake_retrieve
        uc = _build_use_case(retriever=retriever, llm=llm)

        with pytest.raises(InsufficientContextError):
            await uc.execute(AnswerQuestionRequest(question="Test?"))

        llm.generate.assert_not_called()

    @pytest.mark.asyncio
    async def test_trace_not_saved_when_insufficient(self):
        retriever = AsyncMock()
        trace_store = AsyncMock()

        async def fake_retrieve(query, top_k=5):
            return _make_context([0.10], query)

        retriever.retrieve.side_effect = fake_retrieve
        uc = _build_use_case(retriever=retriever, trace_store=trace_store)

        with pytest.raises(InsufficientContextError):
            await uc.execute(AnswerQuestionRequest(question="Test?"))

        trace_store.save.assert_not_called()

    @pytest.mark.asyncio
    async def test_custom_policy_threshold_respected(self):
        retriever = AsyncMock()

        async def fake_retrieve(query, top_k=5):
            return _make_context([0.70], query)  # above 0.60, below 0.80

        retriever.retrieve.side_effect = fake_retrieve
        uc = _build_use_case(
            retriever=retriever,
            evaluator=_make_evaluator(threshold=0.80)
        )

        with pytest.raises(InsufficientContextError):
            await uc.execute(AnswerQuestionRequest(question="Test?"))

    @pytest.mark.asyncio
    async def test_top_k_passed_to_retriever(self):
        retriever = AsyncMock()
        llm = AsyncMock()
        captured = {}

        async def fake_retrieve(query, top_k=5):
            captured["top_k"] = top_k
            return _make_context([0.88], query)

        async def fake_generate(query, context, trace_id):
            return _make_answer(query, context, trace_id)

        retriever.retrieve.side_effect = fake_retrieve
        llm.generate.side_effect = fake_generate

        uc = _build_use_case(retriever=retriever, llm=llm)
        await uc.execute(AnswerQuestionRequest(question="Test?", top_k=10))

        assert captured["top_k"] == 10
