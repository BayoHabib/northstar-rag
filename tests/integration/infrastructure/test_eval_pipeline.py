"""
Integration test: QuestionAnswered → OnlineEvalEventHandler → EvalOrchestrator.

Task 1 fix: QuestionAnswered constructed with current contract (trace_id + query_text).
Task 5 fix: session_id removed from event construction everywhere.

The handler loads the full trace from TraceStorePort — the event is just the trigger.
"""

import pytest
from unittest.mock import AsyncMock, MagicMock

from domain.entities import GeneratedAnswer, Query, RetrievedChunk, RetrievedContext
from domain.events import DocumentIngested, QuestionAnswered
from domain.value_objects import ModelIdentifier, RelevanceScore
from evaluation.batch_eval import OnlineEvalEventHandler
from evaluation.domain.eval_case import EvalScore
from evaluation.orchestrator import EvalOrchestrator
from infrastructure.evaluation.in_memory_eval_store import InMemoryEvalStore
from infrastructure.persistence.in_memory_event_bus import InMemoryEventBus
from infrastructure.persistence.in_memory_trace_store import InMemoryTraceStore


def _stub_scorer(metric: str, value: float):
    scorer = MagicMock()
    scorer.metric_name = metric
    scorer.score = AsyncMock(
        return_value=EvalScore(metric_name=metric, value=value, scorer_id="stub")
    )
    return scorer


def _make_answer(
    trace_id: str,
    question: str = "What is the capital of France?",
    answer_text: str = "Paris.",
    context_text: str = "Paris is the capital of France.",
    session_id: str | None = None,
    metadata: dict | None = None,
):
    query = Query(text=question, session_id=session_id)
    context = RetrievedContext(
        query=query,
        chunks=[RetrievedChunk(
            content=context_text,
            source_id="doc-1",
            relevance_score=RelevanceScore(0.91),
        )],
    )
    return GeneratedAnswer(
        text=answer_text,
        query=query,
        context=context,
        model=ModelIdentifier(provider="openai", name="gpt-4o"),
        trace_id=trace_id,
        metadata=metadata or {},
    )


def _make_handler(eval_store=None, trace_store=None, scorers=None):
    es = eval_store or InMemoryEvalStore()
    ts = trace_store or InMemoryTraceStore()
    sc = scorers or [_stub_scorer("faithfulness", 0.88)]
    orchestrator = EvalOrchestrator(scorers=sc, eval_store=es)
    return OnlineEvalEventHandler(orchestrator=orchestrator, trace_store=ts), es, ts


@pytest.mark.asyncio
async def test_handler_loads_trace_and_builds_eval_case_from_real_context():
    """
    Core test for the lightweight-event / rich-trace pattern.
    Event carries only trace_id + query_text.
    Handler loads full answer (including context.as_text()) from trace store.
    """
    handler, eval_store, trace_store = _make_handler()
    bus = InMemoryEventBus(fire_and_forget=False)
    bus.subscribe(QuestionAnswered, handler.handle)

    real_context_text = "Paris is the capital of France."
    answer = _make_answer("trace-001", context_text=real_context_text)
    await trace_store.save(answer)

    # Lightweight event — no answer_text, no source_ids, no session_id.
    await bus.publish(QuestionAnswered(
        trace_id="trace-001",
        query_text="What is the capital of France?",
    ))

    results = await eval_store.list_results_for_trace("trace-001")
    assert len(results) == 1
    assert real_context_text in results[0].case.retrieved_context
    assert results[0].case.question == "What is the capital of France?"
    assert results[0].case.generated_answer == "Paris."


@pytest.mark.asyncio
async def test_handler_builds_metadata_from_trace():
    """Metadata in EvalCase comes from the persisted trace, not the event."""
    handler, eval_store, trace_store = _make_handler()
    bus = InMemoryEventBus(fire_and_forget=False)
    bus.subscribe(QuestionAnswered, handler.handle)

    answer = _make_answer("trace-meta-001", session_id="session-42")
    await trace_store.save(answer)

    await bus.publish(QuestionAnswered(trace_id="trace-meta-001", query_text="Q?"))

    results = await eval_store.list_results_for_trace("trace-meta-001")
    assert results[0].case.metadata["model"] == "openai/gpt-4o"
    # session_id comes from the trace, not the event
    assert results[0].case.metadata["session_id"] == "session-42"


@pytest.mark.asyncio
async def test_handler_preserves_profile_metadata_from_trace():
    handler, eval_store, trace_store = _make_handler()
    bus = InMemoryEventBus(fire_and_forget=False)
    bus.subscribe(QuestionAnswered, handler.handle)

    answer = _make_answer(
        "trace-profile-001",
        metadata={"assistant_profile": "support_assistant"},
    )
    await trace_store.save(answer)

    await bus.publish(QuestionAnswered(trace_id="trace-profile-001", query_text="Q?"))

    results = await eval_store.list_results_for_trace("trace-profile-001")
    assert results[0].case.metadata["assistant_profile"] == "support_assistant"


@pytest.mark.asyncio
async def test_missing_trace_does_not_crash_handler():
    """TraceNotFoundError is logged and swallowed — no eval result, no exception."""
    handler, eval_store, _ = _make_handler()
    bus = InMemoryEventBus(fire_and_forget=False)
    bus.subscribe(QuestionAnswered, handler.handle)

    await bus.publish(QuestionAnswered(trace_id="nonexistent", query_text="Q?"))

    assert eval_store.result_count == 0


@pytest.mark.asyncio
async def test_non_question_answered_event_ignored():
    """Handler silently ignores events it does not handle."""
    handler, eval_store, _ = _make_handler()
    bus = InMemoryEventBus(fire_and_forget=False)
    bus.subscribe(DocumentIngested, handler.handle)

    await bus.publish(
        DocumentIngested(document_id="d1", source_uri="file://x.pdf", chunk_count=3)
    )

    assert eval_store.result_count == 0


@pytest.mark.asyncio
async def test_scorer_failure_does_not_crash_handler():
    """EvalOrchestrator absorbs scorer failures — handler must not propagate them."""
    bad_scorer = MagicMock()
    bad_scorer.metric_name = "faithfulness"
    bad_scorer.score = AsyncMock(side_effect=RuntimeError("scorer exploded"))

    handler, eval_store, trace_store = _make_handler(scorers=[bad_scorer])
    bus = InMemoryEventBus(fire_and_forget=False)
    bus.subscribe(QuestionAnswered, handler.handle)

    answer = _make_answer("trace-bad-scorer")
    await trace_store.save(answer)

    # Must not raise.
    await bus.publish(QuestionAnswered(trace_id="trace-bad-scorer", query_text="Q?"))

    results = await eval_store.list_results_for_trace("trace-bad-scorer")
    assert len(results) == 1
    assert results[0].scores == {}  # empty — scorer failed, but result still stored


@pytest.mark.asyncio
async def test_event_contract_is_lightweight():
    """
    Regression guard: QuestionAnswered must not carry answer content.
    If this test fails, the event has grown unexpectedly.
    """
    event = QuestionAnswered(trace_id="t1", query_text="Q?")

    assert event.trace_id == "t1"
    assert event.query_text == "Q?"
    assert not hasattr(event, "answer_text")
    assert not hasattr(event, "source_ids")
    assert not hasattr(event, "model_identifier")
    assert not hasattr(event, "session_id")
