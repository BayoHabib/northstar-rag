"""
LangGraph Agent Adapter

Implements an AgentOrchestratorPort using LangGraph for multi-step
reasoning workflows. LangGraph stays entirely within this file and
infrastructure/graph/. It never appears in domain or application code.

When to use this adapter vs. the direct RAG flow:
- Direct RAG (AnswerQuestionUseCase): single retrieve → generate cycle.
  Fast, predictable, good for most Q&A.
- LangGraph agent: multi-step reasoning, tool use, self-correction loops.
  Use when queries require decomposition, conditional retrieval, or
  multiple rounds of context gathering before generation.

The use case that calls this adapter does NOT know LangGraph is involved.
It calls agent_orchestrator.run(query, context) through the port.
The graph topology is an infrastructure implementation detail.

Port contract (defined separately in domain/ports/agent_orchestrator.py
if agents become a first-class use case):

    class AgentOrchestratorPort(Protocol):
        async def run(self, query: Query, initial_context: RetrievedContext) -> GeneratedAnswer:
            ...
"""

from __future__ import annotations

import logging
from typing import Any, TypedDict

logger = logging.getLogger(__name__)

try:
    from langgraph.graph import StateGraph, END
except ImportError as exc:
    raise ImportError("langgraph package required for LangGraphAgentAdapter") from exc

from domain.entities import GeneratedAnswer, Query, RetrievedContext
from domain.exceptions import GenerationError
from domain.ports.llm import LLMPort
from domain.ports.retriever import RetrieverPort


# ---------------------------------------------------------------------------
# Agent state schema — typed dict that travels through the graph nodes
# ---------------------------------------------------------------------------

class AgentState(TypedDict):
    query: Query
    context: RetrievedContext
    answer_draft: str
    trace_id: str
    iteration: int
    needs_more_context: bool
    final_answer: str


# ---------------------------------------------------------------------------
# Adapter
# ---------------------------------------------------------------------------

class LangGraphAgentAdapter:
    """
    Multi-step agent using LangGraph for orchestration.
    Satisfies AgentOrchestratorPort structurally.

    Graph topology:
        retrieve → assess_context → [generate | retrieve_more] → finalize

    - retrieve: initial context retrieval.
    - assess_context: checks if context is sufficient for a confident answer.
    - retrieve_more: if context insufficient, expands query and retrieves again.
    - generate: drafts an answer using the LLM.
    - finalize: applies post-processing (citation insertion, length checks).

    The loop terminates after MAX_ITERATIONS even if context is still weak,
    preventing infinite retrieval loops.
    """

    MAX_ITERATIONS = 3

    def __init__(
        self,
        retriever: RetrieverPort,
        llm: LLMPort,
        top_k: int = 5,
    ) -> None:
        self._retriever = retriever
        self._llm = llm
        self._top_k = top_k
        self._graph: Any = self._build_graph()

    def _build_graph(self) -> Any:
        """
        Builds and compiles the LangGraph state machine.
        This is infrastructure configuration — graph topology is not business logic.
        """
        builder: StateGraph = StateGraph(AgentState)

        builder.add_node("retrieve", self._node_retrieve)
        builder.add_node("assess_context", self._node_assess_context)
        builder.add_node("retrieve_more", self._node_retrieve_more)
        builder.add_node("generate", self._node_generate)
        builder.add_node("finalize", self._node_finalize)

        builder.set_entry_point("retrieve")
        builder.add_edge("retrieve", "assess_context")

        # Conditional branch: sufficient context → generate, else → retrieve_more
        builder.add_conditional_edges(
            "assess_context",
            self._route_after_assessment,
            {
                "generate": "generate",
                "retrieve_more": "retrieve_more",
            },
        )
        builder.add_edge("retrieve_more", "assess_context")
        builder.add_edge("generate", "finalize")
        builder.add_edge("finalize", END)

        return builder.compile()

    # ------------------------------------------------------------------
    # Port entry point
    # ------------------------------------------------------------------

    async def run(
        self,
        query: Query,
        initial_context: RetrievedContext,
        trace_id: str,
    ) -> GeneratedAnswer:
        """
        Runs the LangGraph agent workflow.
        The caller (use case) sees only: give me a GeneratedAnswer.
        """
        initial_state: AgentState = {
            "query": query,
            "context": initial_context,
            "answer_draft": "",
            "trace_id": trace_id,
            "iteration": 0,
            "needs_more_context": False,
            "final_answer": "",
        }

        try:
            final_state: AgentState = await self._graph.ainvoke(initial_state)
        except Exception as exc:
            raise GenerationError(f"LangGraph agent failed: {exc}") from exc

        # Re-use the LLM adapter to produce a proper GeneratedAnswer domain object
        # (the graph produced a text draft; we wrap it in the domain entity here)
        from domain.value_objects import ModelIdentifier
        return GeneratedAnswer(
            text=final_state["final_answer"],
            query=query,
            context=final_state["context"],
            model=ModelIdentifier(provider="langgraph", name="multi-step-agent"),
            trace_id=trace_id,
        )

    # ------------------------------------------------------------------
    # Graph nodes — async functions that transform AgentState
    # ------------------------------------------------------------------

    async def _node_retrieve(self, state: AgentState) -> AgentState:
        """Initial retrieval step."""
        context = await self._retriever.retrieve(state["query"], top_k=self._top_k)
        return {**state, "context": context}

    async def _node_assess_context(self, state: AgentState) -> AgentState:
        """
        Decides whether the current context is sufficient.
        In production, this could invoke an LLM to assess context quality.
        Here: simple domain rule (is_sufficient) + iteration cap.
        """
        context: RetrievedContext = state["context"]
        iteration: int = state["iteration"]
        has_minimum_context = len(context.chunks) > 0

        needs_more = not has_minimum_context and iteration < self.MAX_ITERATIONS
        logger.debug(
            "assess_context: sufficient=%s iteration=%d needs_more=%s",
            has_minimum_context, iteration, needs_more,
        )
        return {**state, "needs_more_context": needs_more, "iteration": iteration + 1}

    async def _node_retrieve_more(self, state: AgentState) -> AgentState:
        """
        Expands the query to gather additional context.
        Strategy: append 'explain in detail' to broaden retrieval coverage.
        In production: use LLM to generate sub-queries (HyDE or query expansion).
        """
        original_query: Query = state["query"]
        expanded_query = Query(
            text=f"{original_query.text} Provide detailed background and explanation.",
            session_id=original_query.session_id,
        )
        more_context = await self._retriever.retrieve(expanded_query, top_k=self._top_k + 3)

        # Merge chunks from both retrievals, deduplicated by source_id
        existing_ids = {c.source_id for c in state["context"].chunks}
        new_chunks = [c for c in more_context.chunks if c.source_id not in existing_ids]
        merged_chunks = state["context"].chunks + new_chunks

        from domain.entities import RetrievedContext
        merged_context = RetrievedContext(query=original_query, chunks=merged_chunks)

        logger.debug(
            "retrieve_more: added %d new chunks (total %d)",
            len(new_chunks), len(merged_chunks),
        )
        return {**state, "context": merged_context}

    async def _node_generate(self, state: AgentState) -> AgentState:
        """Generates a draft answer using the LLM port."""
        answer = await self._llm.generate(
            state["query"], state["context"], state["trace_id"]
        )
        return {**state, "answer_draft": answer.text}

    async def _node_finalize(self, state: AgentState) -> AgentState:
        """
        Post-processing: could add citations, truncation, format enforcement.
        Currently: passes draft through. Extend without touching other nodes.
        """
        return {**state, "final_answer": state["answer_draft"]}

    # ------------------------------------------------------------------
    # Routing function
    # ------------------------------------------------------------------

    @staticmethod
    def _route_after_assessment(state: AgentState) -> str:
        return "retrieve_more" if state["needs_more_context"] else "generate"
