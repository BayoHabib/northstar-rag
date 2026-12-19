"""
Secondary use cases.

RetrieveChunksUseCase  — UC-03
StreamAnswerUseCase    — UC-05  (trace-symmetric with AnswerQuestionUseCase)
SubmitFeedbackUseCase  — UC-07

Event contract (Task 5): QuestionAnswered carries only trace_id + query_text.
session_id removed from event — it is in the persisted trace.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from typing import Any

from application.dtos import (
    RetrieveChunksRequest,
    RetrieveChunksResponse,
    RetrievedChunkDTO,
    StreamAnswerRequest,
    SubmitFeedbackRequest,
    SubmitFeedbackResponse,
)
from application.policies import ContextSufficiencyEvaluator
from domain.entities import GeneratedAnswer, HumanFeedback, Query
from domain.events import HumanFeedbackReceived, QuestionAnswered
from domain.exceptions import InsufficientContextError
from domain.ports.event_bus import EventBusPort, TraceStorePort
from domain.ports.llm import LLMPort
from domain.ports.retriever import RetrieverPort


# ---------------------------------------------------------------------------
# UC-03: RetrieveChunks
# ---------------------------------------------------------------------------

class RetrieveChunksUseCase:
    def __init__(
        self,
        retriever: RetrieverPort,
        sufficiency_evaluator: ContextSufficiencyEvaluator,
    ) -> None:
        self._retriever = retriever
        self._evaluator = sufficiency_evaluator

    async def execute(self, request: RetrieveChunksRequest) -> RetrieveChunksResponse:
        query = Query(text=request.query_text)
        context = await self._retriever.retrieve(query, top_k=request.top_k)
        relevant_ids = {c.source_id for c in self._evaluator.relevant_chunks(context)}

        return RetrieveChunksResponse(
            query_id=query.id,
            is_sufficient=self._evaluator.is_sufficient(context),
            chunks=[
                RetrievedChunkDTO(
                    content=chunk.content,
                    source_id=chunk.source_id,
                    relevance_score=float(chunk.relevance_score),
                    is_relevant=chunk.source_id in relevant_ids,
                )
                for chunk in context.chunks
            ],
        )


# ---------------------------------------------------------------------------
# UC-05: StreamAnswer — trace-symmetric with AnswerQuestionUseCase
# ---------------------------------------------------------------------------

class StreamAnswerUseCase:
    """
    Streaming variant of AnswerQuestionUseCase.

    Event order (guaranteed):
      1. All chunks yielded to caller.
      2. trace_store.save(GeneratedAnswer)
      3. event_bus.publish(QuestionAnswered)  ← only after save succeeds

    If the stream fails before completion: no trace saved, no event published.
    Event carries only trace_id + query_text (session_id is in the trace).
    """

    def __init__(
        self,
        retriever: RetrieverPort,
        llm: LLMPort,
        trace_store: TraceStorePort,
        event_bus: EventBusPort,
        sufficiency_evaluator: ContextSufficiencyEvaluator,
        trace_metadata: dict[str, Any] | None = None,
    ) -> None:
        self._retriever = retriever
        self._llm = llm
        self._trace_store = trace_store
        self._event_bus = event_bus
        self._evaluator = sufficiency_evaluator
        self._trace_metadata = trace_metadata or {}

    async def execute(self, request: StreamAnswerRequest) -> AsyncGenerator[str, None]:
        query = Query(text=request.question, session_id=request.session_id)
        trace_id = str(uuid.uuid4())

        context = await self._retriever.retrieve(query, top_k=request.top_k)

        if not self._evaluator.is_sufficient(context):
            raise InsufficientContextError(
                f"Retrieved context is insufficient for query '{query.id}'."
            )

        return self._stream_and_persist(query, context, trace_id)

    async def _stream_and_persist(
        self,
        query: Query,
        context,
        trace_id: str,
    ) -> AsyncGenerator[str, None]:
        assembled: list[str] = []
        raw_stream = await self._llm.stream(query, context, trace_id)

        # Phase 1: yield chunks. Any exception here propagates without side effects.
        async for chunk in raw_stream:
            assembled.append(chunk)
            yield chunk

        # Phase 2: stream completed cleanly. Persist then notify.
        full_text = "".join(assembled)

        answer = GeneratedAnswer(
            text=full_text,
            query=query,
            context=context,
            model=self._llm.model_identifier,
            trace_id=trace_id,
            metadata=dict(self._trace_metadata),
        )

        await self._trace_store.save(answer)

        # Lightweight event — session_id is in the trace, not the event.
        await self._event_bus.publish(
            QuestionAnswered(
                trace_id=trace_id,
                query_text=query.text,
            )
        )


# ---------------------------------------------------------------------------
# UC-07: SubmitHumanFeedback
# ---------------------------------------------------------------------------

class SubmitFeedbackUseCase:
    def __init__(
        self,
        trace_store: TraceStorePort,
        event_bus: EventBusPort,
    ) -> None:
        self._trace_store = trace_store
        self._event_bus = event_bus

    async def execute(self, request: SubmitFeedbackRequest) -> SubmitFeedbackResponse:
        feedback = HumanFeedback(
            trace_id=request.trace_id,
            rating=request.rating,
            comment=request.comment,
            reviewer_id=request.reviewer_id,
        )

        await self._trace_store.save_feedback(feedback)

        await self._event_bus.publish(
            HumanFeedbackReceived(
                trace_id=feedback.trace_id,
                rating=feedback.rating,
                reviewer_id=feedback.reviewer_id,
            )
        )

        return SubmitFeedbackResponse(trace_id=feedback.trace_id, accepted=True)
