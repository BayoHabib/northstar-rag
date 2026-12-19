from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from domain.entities import GeneratedAnswer, Query, RetrievedChunk, RetrievedContext
from domain.exceptions import GenerationError
from domain.value_objects import ModelIdentifier, RelevanceScore


@pytest.fixture
def query() -> Query:
    return Query(text="What is your return policy?", session_id="session-1")


def _chunk(source_id: str, score: float = 0.8) -> RetrievedChunk:
    return RetrievedChunk(
        content=f"Chunk for {source_id}",
        source_id=source_id,
        relevance_score=RelevanceScore(score),
    )


def _context(query: Query, source_ids: list[str]) -> RetrievedContext:
    return RetrievedContext(query=query, chunks=[_chunk(source_id) for source_id in source_ids])


class TestLangGraphAgentAdapter:
    @pytest.mark.asyncio
    async def test_run_returns_generated_answer_from_final_state(self, query: Query):
        pytest.importorskip("langgraph")
        from infrastructure.graph.langgraph_agent_adapter import LangGraphAgentAdapter

        final_context = _context(query, ["returns-policy"])
        fake_graph = SimpleNamespace(
            ainvoke=AsyncMock(return_value={"final_answer": "30 days", "context": final_context})
        )

        with patch.object(LangGraphAgentAdapter, "_build_graph", return_value=fake_graph):
            adapter = LangGraphAgentAdapter(retriever=SimpleNamespace(), llm=SimpleNamespace())

        result = await adapter.run(query, initial_context=_context(query, []), trace_id="trace-1")

        assert isinstance(result, GeneratedAnswer)
        assert result.text == "30 days"
        assert result.context is final_context
        assert result.model == ModelIdentifier(provider="langgraph", name="multi-step-agent")

    @pytest.mark.asyncio
    async def test_run_wraps_graph_errors(self, query: Query):
        pytest.importorskip("langgraph")
        from infrastructure.graph.langgraph_agent_adapter import LangGraphAgentAdapter

        fake_graph = SimpleNamespace(ainvoke=AsyncMock(side_effect=RuntimeError("graph exploded")))

        with patch.object(LangGraphAgentAdapter, "_build_graph", return_value=fake_graph):
            adapter = LangGraphAgentAdapter(retriever=SimpleNamespace(), llm=SimpleNamespace())

        with pytest.raises(GenerationError, match="LangGraph agent failed"):
            await adapter.run(query, initial_context=_context(query, []), trace_id="trace-2")

    @pytest.mark.asyncio
    async def test_node_assess_context_requests_more_when_empty(self, query: Query):
        pytest.importorskip("langgraph")
        from infrastructure.graph.langgraph_agent_adapter import LangGraphAgentAdapter

        with patch.object(LangGraphAgentAdapter, "_build_graph", return_value=SimpleNamespace()):
            adapter = LangGraphAgentAdapter(retriever=SimpleNamespace(), llm=SimpleNamespace())

        state = {
            "query": query,
            "context": _context(query, []),
            "answer_draft": "",
            "trace_id": "trace-3",
            "iteration": 0,
            "needs_more_context": False,
            "final_answer": "",
        }

        updated = await adapter._node_assess_context(state)

        assert updated["needs_more_context"] is True
        assert updated["iteration"] == 1

    @pytest.mark.asyncio
    async def test_node_assess_context_stops_at_iteration_cap(self, query: Query):
        pytest.importorskip("langgraph")
        from infrastructure.graph.langgraph_agent_adapter import LangGraphAgentAdapter

        with patch.object(LangGraphAgentAdapter, "_build_graph", return_value=SimpleNamespace()):
            adapter = LangGraphAgentAdapter(retriever=SimpleNamespace(), llm=SimpleNamespace())

        state = {
            "query": query,
            "context": _context(query, []),
            "answer_draft": "",
            "trace_id": "trace-4",
            "iteration": adapter.MAX_ITERATIONS,
            "needs_more_context": False,
            "final_answer": "",
        }

        updated = await adapter._node_assess_context(state)

        assert updated["needs_more_context"] is False

    @pytest.mark.asyncio
    async def test_node_retrieve_more_merges_unique_chunks(self, query: Query):
        pytest.importorskip("langgraph")
        from infrastructure.graph.langgraph_agent_adapter import LangGraphAgentAdapter

        base_context = _context(query, ["doc-a"])
        more_context = _context(query, ["doc-a", "doc-b"])

        retriever = SimpleNamespace(retrieve=AsyncMock(return_value=more_context))
        with patch.object(LangGraphAgentAdapter, "_build_graph", return_value=SimpleNamespace()):
            adapter = LangGraphAgentAdapter(retriever=retriever, llm=SimpleNamespace(), top_k=5)

        state = {
            "query": query,
            "context": base_context,
            "answer_draft": "",
            "trace_id": "trace-5",
            "iteration": 1,
            "needs_more_context": True,
            "final_answer": "",
        }

        updated = await adapter._node_retrieve_more(state)

        assert len(updated["context"].chunks) == 2
        assert [c.source_id for c in updated["context"].chunks] == ["doc-a", "doc-b"]

        called_query = retriever.retrieve.await_args.args[0]
        assert called_query.text.endswith("Provide detailed background and explanation.")
        assert retriever.retrieve.await_args.kwargs["top_k"] == 8

    @pytest.mark.asyncio
    async def test_node_generate_and_finalize(self, query: Query):
        pytest.importorskip("langgraph")
        from infrastructure.graph.langgraph_agent_adapter import LangGraphAgentAdapter

        context = _context(query, ["doc-a"])
        llm = SimpleNamespace(
            generate=AsyncMock(
                return_value=GeneratedAnswer(
                    text="Draft answer",
                    query=query,
                    context=context,
                    model=ModelIdentifier(provider="openai", name="gpt-4o-mini"),
                    trace_id="trace-6",
                )
            )
        )

        with patch.object(LangGraphAgentAdapter, "_build_graph", return_value=SimpleNamespace()):
            adapter = LangGraphAgentAdapter(retriever=SimpleNamespace(), llm=llm)

        state = {
            "query": query,
            "context": context,
            "answer_draft": "",
            "trace_id": "trace-6",
            "iteration": 0,
            "needs_more_context": False,
            "final_answer": "",
        }

        generated = await adapter._node_generate(state)
        finalized = await adapter._node_finalize(generated)

        assert generated["answer_draft"] == "Draft answer"
        assert finalized["final_answer"] == "Draft answer"

    def test_route_after_assessment(self):
        pytest.importorskip("langgraph")
        from infrastructure.graph.langgraph_agent_adapter import LangGraphAgentAdapter

        assert LangGraphAgentAdapter._route_after_assessment({"needs_more_context": True}) == "retrieve_more"
        assert LangGraphAgentAdapter._route_after_assessment({"needs_more_context": False}) == "generate"

    @pytest.mark.asyncio
    async def test_node_retrieve_calls_retriever_with_top_k(self, query: Query):
        """Test that _node_retrieve invokes retriever and stores context."""
        pytest.importorskip("langgraph")
        from infrastructure.graph.langgraph_agent_adapter import LangGraphAgentAdapter

        context = _context(query, ["doc-a", "doc-b"])
        retriever = SimpleNamespace(retrieve=AsyncMock(return_value=context))

        with patch.object(LangGraphAgentAdapter, "_build_graph", return_value=SimpleNamespace()):
            adapter = LangGraphAgentAdapter(retriever=retriever, llm=SimpleNamespace(), top_k=7)

        state = {
            "query": query,
            "context": _context(query, []),
            "answer_draft": "",
            "trace_id": "trace-retrieve",
            "iteration": 0,
            "needs_more_context": False,
            "final_answer": "",
        }

        updated = await adapter._node_retrieve(state)

        retriever.retrieve.assert_awaited_once_with(query, top_k=7)
        assert updated["context"] is context

    @pytest.mark.asyncio
    async def test_node_assess_context_sufficient_with_chunks(self, query: Query):
        """Test that assess_context doesn't request more when chunks exist."""
        pytest.importorskip("langgraph")
        from infrastructure.graph.langgraph_agent_adapter import LangGraphAgentAdapter

        with patch.object(LangGraphAgentAdapter, "_build_graph", return_value=SimpleNamespace()):
            adapter = LangGraphAgentAdapter(retriever=SimpleNamespace(), llm=SimpleNamespace())

        state = {
            "query": query,
            "context": _context(query, ["doc-a"]),
            "answer_draft": "",
            "trace_id": "trace-sufficient",
            "iteration": 0,
            "needs_more_context": False,
            "final_answer": "",
        }

        updated = await adapter._node_assess_context(state)

        assert updated["needs_more_context"] is False
        assert updated["iteration"] == 1

    @pytest.mark.asyncio
    async def test_node_retrieve_more_empty_new_chunks(self, query: Query):
        """Test retrieve_more when all new chunks are duplicates."""
        pytest.importorskip("langgraph")
        from infrastructure.graph.langgraph_agent_adapter import LangGraphAgentAdapter

        base_context = _context(query, ["doc-a", "doc-b"])
        more_context = _context(query, ["doc-a", "doc-b"])  # Same chunks

        retriever = SimpleNamespace(retrieve=AsyncMock(return_value=more_context))
        with patch.object(LangGraphAgentAdapter, "_build_graph", return_value=SimpleNamespace()):
            adapter = LangGraphAgentAdapter(retriever=retriever, llm=SimpleNamespace())

        state = {
            "query": query,
            "context": base_context,
            "answer_draft": "",
            "trace_id": "trace-no-new",
            "iteration": 1,
            "needs_more_context": True,
            "final_answer": "",
        }

        updated = await adapter._node_retrieve_more(state)

        # Should have same chunks, no duplicates added
        assert len(updated["context"].chunks) == 2
        assert [c.source_id for c in updated["context"].chunks] == ["doc-a", "doc-b"]

    @pytest.mark.asyncio
    async def test_node_generate_handles_llm_error(self, query: Query):
        """Test that node_generate propagates LLM errors."""
        pytest.importorskip("langgraph")
        from infrastructure.graph.langgraph_agent_adapter import LangGraphAgentAdapter

        context = _context(query, ["doc-a"])
        llm = SimpleNamespace(
            generate=AsyncMock(side_effect=RuntimeError("LLM connection failed"))
        )

        with patch.object(LangGraphAgentAdapter, "_build_graph", return_value=SimpleNamespace()):
            adapter = LangGraphAgentAdapter(retriever=SimpleNamespace(), llm=llm)

        state = {
            "query": query,
            "context": context,
            "answer_draft": "",
            "trace_id": "trace-gen-error",
            "iteration": 0,
            "needs_more_context": False,
            "final_answer": "",
        }

        with pytest.raises(RuntimeError, match="LLM connection failed"):
            await adapter._node_generate(state)

    def test_build_graph_creates_compiled_graph(self, query: Query):
        """Test that _build_graph produces a compiled LangGraph StateGraph."""
        pytest.importorskip("langgraph")
        from infrastructure.graph.langgraph_agent_adapter import LangGraphAgentAdapter

        adapter = LangGraphAgentAdapter(
            retriever=SimpleNamespace(), llm=SimpleNamespace()
        )
        graph = adapter._graph

        # Graph should be compiled (have ainvoke method)
        assert hasattr(graph, "ainvoke")
        # Graph should be the result of .compile()
        assert callable(graph.ainvoke)
