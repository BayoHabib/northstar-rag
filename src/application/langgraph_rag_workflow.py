"""
LangGraph-based RAG workflow: retrieve → rerank → synthesize.

This module implements the same answer-question pipeline as
AnswerQuestionUseCase but expressed as an explicit LangGraph StateGraph.
Each step is a named node, making the workflow inspectable, resumable,
and easy to extend with conditional edges (e.g. self-critique, re-retrieval).

Usage (standalone):
    from src.application.langgraph_rag_workflow import build_rag_graph, RagState
    graph = build_rag_graph(retriever, reranker, llm, sufficiency_evaluator)
    result = await graph.ainvoke(RagState(query="What is the return policy?"))

Usage (as a drop-in inside AnswerQuestionUseCase):
    The graph exposes the same interface as the use case — just swap the
    execute() body to call graph.ainvoke() instead.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from langgraph.graph import END, StateGraph

from application.dtos import AnswerQuestionResponse, SourceReference
from application.policies import ContextSufficiencyEvaluator
from domain.entities import Query, RetrievedChunk, RetrievedContext
from domain.exceptions import InsufficientContextError
from domain.ports.llm import LLMPort
from domain.ports.retriever import RetrieverPort


# ---------------------------------------------------------------------------
# State — the single dict-like object that flows through all nodes
# ---------------------------------------------------------------------------

@dataclass
class RagState:
    """Mutable workflow state threaded through every node."""

    # Input
    query: str
    top_k: int = 5
    session_id: Optional[str] = None

    # Populated by nodes
    trace_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    query_obj: Optional[Query] = None
    raw_chunks: list[RetrievedChunk] = field(default_factory=list)
    reranked_chunks: list[RetrievedChunk] = field(default_factory=list)
    context: Optional[RetrievedContext] = None
    answer_text: str = ""
    model_identifier: str = ""
    sources: list[SourceReference] = field(default_factory=list)
    error: Optional[str] = None


# ---------------------------------------------------------------------------
# Node implementations
# ---------------------------------------------------------------------------

async def _node_retrieve(
    state: RagState,
    retriever: RetrieverPort,
) -> RagState:
    """Node 1 — vector retrieval: query → top-k chunks."""
    query_obj = Query(text=state.query, session_id=state.session_id)
    context: RetrievedContext = await retriever.retrieve(query_obj, top_k=state.top_k)
    state.query_obj = query_obj
    state.raw_chunks = list(context.chunks)
    state.context = context
    return state


async def _node_rerank(
    state: RagState,
    sufficiency_evaluator: ContextSufficiencyEvaluator,
    reranker: Optional[Callable[[list[RetrievedChunk]], list[RetrievedChunk]]] = None,
) -> RagState:
    """Node 2 — reranking + sufficiency gate.

    If a ``reranker`` callable is provided (e.g. a cross-encoder), it is
    applied to the raw chunks before the sufficiency check.  When no
    reranker is supplied the node acts as a pure sufficiency gate —
    relevant chunks are extracted from the context using the policy score
    threshold, which already constitutes an implicit rerank by relevance.

    To plug in a cross-encoder:
        from sentence_transformers import CrossEncoder
        model = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
        def my_reranker(chunks):
            scores = model.predict([(state.query, c.text) for c in chunks])
            return [c for _, c in sorted(zip(scores, chunks), reverse=True)]
        graph = build_rag_graph(..., reranker=my_reranker)
    """
    chunks = state.raw_chunks

    if reranker is not None:
        chunks = reranker(chunks)

    # Rebuild context with (re)ranked chunks so the sufficiency evaluator
    # works on the correct ordered list.
    reranked_context = RetrievedContext(
        query=state.query_obj or Query(text=state.query, session_id=state.session_id),
        chunks=list(chunks),
    )
    state.reranked_chunks = list(chunks)
    state.context = reranked_context

    if not sufficiency_evaluator.is_sufficient(reranked_context):
        relevant = sufficiency_evaluator.relevant_chunks(reranked_context)
        state.error = (
            f"Insufficient context: {len(relevant)} relevant chunks found, "
            f"need at least {sufficiency_evaluator.policy.min_sufficient_chunks} "
            f"above score {sufficiency_evaluator.policy.min_relevance_score}."
        )
    return state


async def _node_synthesize(
    state: RagState,
    llm: LLMPort,
) -> RagState:
    """Node 3 — LLM generation: context → grounded answer."""
    if state.error or state.context is None or state.query_obj is None:
        return state

    answer = await llm.generate(state.query_obj, state.context, state.trace_id)
    state.answer_text = answer.text
    state.model_identifier = str(answer.model)
    selected_chunks = state.reranked_chunks or state.raw_chunks
    state.sources = [
        SourceReference(
            source_id=chunk.source_id,
            relevance_score=chunk.relevance_score.value,
            excerpt=chunk.content[:200],
        )
        for chunk in selected_chunks
    ]
    return state


def sufficiency_evaluator_relevant(state: RagState) -> list[RetrievedChunk]:
    """Return reranked chunks (already ordered; use all when no gate needed)."""
    return state.reranked_chunks


# ---------------------------------------------------------------------------
# Edge condition — abort if sufficiency gate failed
# ---------------------------------------------------------------------------

def _should_synthesize(state: RagState) -> str:
    return "synthesize" if state.error is None else END


# ---------------------------------------------------------------------------
# Graph factory
# ---------------------------------------------------------------------------

def build_rag_graph(
    retriever: RetrieverPort,
    llm: LLMPort,
    sufficiency_evaluator: ContextSufficiencyEvaluator,
    reranker: Optional[Callable[[list[RetrievedChunk]], list[RetrievedChunk]]] = None,
) -> Any:
    """Build and compile the retrieve → rerank → synthesize StateGraph.

    Parameters
    ----------
    retriever:
        Any object implementing ``RetrieverPort`` (in-memory, Qdrant, ES…).
    llm:
        Any object implementing ``LLMPort`` (OpenAI, Anthropic, Gemini…).
    sufficiency_evaluator:
        Policy-based chunk relevance gate.
    reranker:
        Optional cross-encoder or scoring function applied in the rerank node.
        Signature: ``(chunks: list[RetrievedChunk]) -> list[RetrievedChunk]``.

    Returns
    -------
    A compiled LangGraph ``CompiledStateGraph`` with a single ``ainvoke``
    entry point that accepts a ``RagState`` and returns a ``RagState``.
    """
    graph: StateGraph = StateGraph(RagState)

    # Register nodes — each is a partial that captures its dependencies.
    import functools

    graph.add_node(
        "retrieve",
        functools.partial(_node_retrieve, retriever=retriever),
    )
    graph.add_node(
        "rerank",
        functools.partial(_node_rerank, sufficiency_evaluator=sufficiency_evaluator, reranker=reranker),
    )
    graph.add_node(
        "synthesize",
        functools.partial(_node_synthesize, llm=llm),
    )

    # Edges
    graph.set_entry_point("retrieve")
    graph.add_edge("retrieve", "rerank")
    graph.add_conditional_edges(
        "rerank",
        _should_synthesize,
        {"synthesize": "synthesize", END: END},
    )
    graph.add_edge("synthesize", END)

    return graph.compile()


# ---------------------------------------------------------------------------
# Convenience wrapper — same interface as AnswerQuestionUseCase.execute()
# ---------------------------------------------------------------------------

async def run_rag_graph(
    question: str,
    retriever: RetrieverPort,
    llm: LLMPort,
    sufficiency_evaluator: ContextSufficiencyEvaluator,
    reranker: Optional[Callable] = None,
    top_k: int = 5,
    session_id: Optional[str] = None,
) -> AnswerQuestionResponse:
    """Thin wrapper: builds + invokes the graph and returns an AnswerQuestionResponse.

    Raises InsufficientContextError when the rerank node sets state.error.
    """
    compiled = build_rag_graph(retriever, llm, sufficiency_evaluator, reranker)
    initial_state = RagState(query=question, top_k=top_k, session_id=session_id)
    final_state_raw = await compiled.ainvoke(initial_state)
    if isinstance(final_state_raw, RagState):
        final_state = final_state_raw
    else:
        final_state = initial_state
        if isinstance(final_state_raw, dict):
            for key, value in final_state_raw.items():
                if hasattr(final_state, key):
                    setattr(final_state, key, value)

    if final_state.error:
        raise InsufficientContextError(final_state.error)

    return AnswerQuestionResponse(
        answer_text=final_state.answer_text,
        trace_id=final_state.trace_id,
        sources=final_state.sources,
        model_identifier=final_state.model_identifier,
    )
