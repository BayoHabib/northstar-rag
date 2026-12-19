from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from application.langgraph_rag_workflow import (
    RagState,
    _node_rerank,
    _node_retrieve,
    _node_synthesize,
    _should_synthesize,
    build_rag_graph,
    run_rag_graph,
)
from application.policies import ContextSufficiencyEvaluator, RetrievalPolicy
from domain.entities import GeneratedAnswer, Query, RetrievedChunk, RetrievedContext
from domain.exceptions import InsufficientContextError
from domain.value_objects import ModelIdentifier, RelevanceScore, TokenCount


def _chunk(source_id: str, score: float, content: str = "content") -> RetrievedChunk:
    return RetrievedChunk(
        content=content,
        source_id=source_id,
        relevance_score=RelevanceScore(score),
    )


def _context(query: Query, chunks: list[RetrievedChunk]) -> RetrievedContext:
    return RetrievedContext(query=query, chunks=chunks)


@pytest.mark.asyncio
async def test_node_retrieve_populates_state_from_retriever() -> None:
    retriever = AsyncMock()

    async def fake_retrieve(query: Query, top_k: int = 5) -> RetrievedContext:
        return _context(query, [_chunk("doc-1", 0.9, "A")])

    retriever.retrieve.side_effect = fake_retrieve
    state = RagState(query="What is RAG?", top_k=3, session_id="sess-1")

    updated = await _node_retrieve(state, retriever)

    assert updated.query_obj is not None
    assert updated.query_obj.text == "What is RAG?"
    assert updated.query_obj.session_id == "sess-1"
    assert len(updated.raw_chunks) == 1
    assert updated.context is not None


@pytest.mark.asyncio
async def test_node_rerank_sets_error_when_context_is_insufficient() -> None:
    evaluator = ContextSufficiencyEvaluator(
        RetrievalPolicy(min_relevance_score=0.8, min_sufficient_chunks=2)
    )
    state = RagState(query="q")
    state.query_obj = Query(text="q")
    state.raw_chunks = [_chunk("doc-1", 0.81)]

    updated = await _node_rerank(state, evaluator)

    assert updated.error is not None
    assert "Insufficient context" in updated.error


@pytest.mark.asyncio
async def test_node_rerank_applies_custom_reranker() -> None:
    evaluator = ContextSufficiencyEvaluator(RetrievalPolicy(min_relevance_score=0.0, min_sufficient_chunks=1))
    state = RagState(query="q")
    state.query_obj = Query(text="q")
    state.raw_chunks = [
        _chunk("doc-a", 0.2, "A"),
        _chunk("doc-b", 0.9, "B"),
    ]

    def reranker(chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
        return list(reversed(chunks))

    updated = await _node_rerank(state, evaluator, reranker=reranker)

    assert [c.source_id for c in updated.reranked_chunks] == ["doc-b", "doc-a"]
    assert updated.context is not None
    assert updated.context.query.text == "q"


@pytest.mark.asyncio
async def test_node_synthesize_skips_when_error_exists() -> None:
    llm = AsyncMock()
    state = RagState(query="q", error="blocked")

    updated = await _node_synthesize(state, llm)

    assert updated.answer_text == ""
    llm.generate.assert_not_called()


@pytest.mark.asyncio
async def test_node_synthesize_builds_sources_from_chunk_content() -> None:
    llm = AsyncMock()
    state = RagState(query="q")
    state.query_obj = Query(text="q")
    state.context = _context(state.query_obj, [_chunk("doc-1", 0.95, "x" * 250)])
    state.reranked_chunks = [_chunk("doc-1", 0.95, "x" * 250)]

    async def fake_generate(query: Query, context: RetrievedContext, trace_id: str) -> GeneratedAnswer:
        return GeneratedAnswer(
            text="answer",
            query=query,
            context=context,
            model=ModelIdentifier(provider="openai", name="gpt-4o"),
            trace_id=trace_id,
            prompt_tokens=TokenCount(10),
            completion_tokens=TokenCount(5),
        )

    llm.generate.side_effect = fake_generate

    updated = await _node_synthesize(state, llm)

    assert updated.answer_text == "answer"
    assert updated.model_identifier == "openai/gpt-4o"
    assert len(updated.sources) == 1
    assert len(updated.sources[0].excerpt) == 200


def test_should_synthesize_branches() -> None:
    assert _should_synthesize(RagState(query="q")) == "synthesize"
    assert _should_synthesize(RagState(query="q", error="nope")) == "__end__"


@pytest.mark.asyncio
async def test_run_rag_graph_returns_answer_response() -> None:
    retriever = AsyncMock()
    llm = AsyncMock()

    async def fake_retrieve(query: Query, top_k: int = 5) -> RetrievedContext:
        return _context(query, [_chunk("doc-1", 0.9, "policy text")])

    async def fake_generate(query: Query, context: RetrievedContext, trace_id: str) -> GeneratedAnswer:
        return GeneratedAnswer(
            text="Policy answer",
            query=query,
            context=context,
            model=ModelIdentifier(provider="openai", name="gpt-4o"),
            trace_id=trace_id,
            prompt_tokens=TokenCount(12),
            completion_tokens=TokenCount(9),
        )

    retriever.retrieve.side_effect = fake_retrieve
    llm.generate.side_effect = fake_generate

    evaluator = ContextSufficiencyEvaluator(RetrievalPolicy(min_relevance_score=0.5, min_sufficient_chunks=1))

    response = await run_rag_graph(
        question="What is your return policy?",
        retriever=retriever,
        llm=llm,
        sufficiency_evaluator=evaluator,
        top_k=4,
        session_id="sess-22",
    )

    assert response.answer_text == "Policy answer"
    assert response.model_identifier == "openai/gpt-4o"
    assert response.trace_id
    assert len(response.sources) == 1


@pytest.mark.asyncio
async def test_run_rag_graph_raises_on_insufficient_context() -> None:
    retriever = AsyncMock()
    llm = AsyncMock()

    async def fake_retrieve(query: Query, top_k: int = 5) -> RetrievedContext:
        return _context(query, [_chunk("doc-1", 0.1, "weak")])

    retriever.retrieve.side_effect = fake_retrieve

    evaluator = ContextSufficiencyEvaluator(RetrievalPolicy(min_relevance_score=0.8, min_sufficient_chunks=1))

    with pytest.raises(InsufficientContextError):
        await run_rag_graph(
            question="hard question",
            retriever=retriever,
            llm=llm,
            sufficiency_evaluator=evaluator,
        )


@pytest.mark.asyncio
async def test_build_rag_graph_compiles_and_invokes_nodes() -> None:
    retriever = AsyncMock()
    llm = AsyncMock()

    async def fake_retrieve(query: Query, top_k: int = 5) -> RetrievedContext:
        return _context(query, [_chunk("doc-1", 0.95, "retrieved")])

    async def fake_generate(query: Query, context: RetrievedContext, trace_id: str) -> GeneratedAnswer:
        return GeneratedAnswer(
            text="ok",
            query=query,
            context=context,
            model=ModelIdentifier(provider="openai", name="gpt-4o"),
            trace_id=trace_id,
            prompt_tokens=TokenCount(1),
            completion_tokens=TokenCount(1),
        )

    retriever.retrieve.side_effect = fake_retrieve
    llm.generate.side_effect = fake_generate
    evaluator = ContextSufficiencyEvaluator(RetrievalPolicy(min_relevance_score=0.0, min_sufficient_chunks=1))

    graph = build_rag_graph(
        retriever=retriever,
        llm=llm,
        sufficiency_evaluator=evaluator,
    )

    result = await graph.ainvoke(RagState(query="Hello"))
    result_map = result if isinstance(result, dict) else vars(result)

    assert result_map["answer_text"] == "ok"
    assert result_map["error"] is None
    assert len(result_map["sources"]) == 1
