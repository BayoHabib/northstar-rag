"""
AnswerQuestionUseCase — UC-01.

Orchestrates: retrieve → validate policy → generate → save trace → publish event.

Event contract: QuestionAnswered carries only trace_id + query_text.
session_id is NOT forwarded to the event — it is in the persisted trace.
"""

from __future__ import annotations

import uuid
from dataclasses import replace
from typing import Any

from application.dtos import AnswerQuestionRequest, AnswerQuestionResponse, SourceReference
from application.policies import ContextSufficiencyEvaluator
from domain.entities import Query
from domain.events import QuestionAnswered
from domain.exceptions import InsufficientContextError
from domain.ports.event_bus import EventBusPort, TraceStorePort
from domain.ports.llm import LLMPort
from domain.ports.retriever import RetrieverPort


class AnswerQuestionUseCase:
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

    async def execute(self, request: AnswerQuestionRequest) -> AnswerQuestionResponse:
        query = Query(text=request.question, session_id=request.session_id)
        trace_id = str(uuid.uuid4())

        context = await self._retriever.retrieve(query, top_k=request.top_k)

        if not self._evaluator.is_sufficient(context):
            relevant = self._evaluator.relevant_chunks(context)
            raise InsufficientContextError(
                f"Retrieved context is insufficient for query '{query.id}'. "
                f"Found {len(relevant)} chunks above score "
                f"{self._evaluator.policy.min_relevance_score}, "
                f"need at least {self._evaluator.policy.min_sufficient_chunks}."
            )

        answer = await self._llm.generate(query, context, trace_id)
        if self._trace_metadata:
            answer = replace(
                answer,
                metadata={**answer.metadata, **self._trace_metadata},
            )
        await self._trace_store.save(answer)

        # Lightweight event — trace_id and query_text only.
        # session_id is in the trace; load it from TraceStorePort if needed.
        await self._event_bus.publish(
            QuestionAnswered(
                trace_id=trace_id,
                query_text=query.text,
            )
        )

        return AnswerQuestionResponse(
            answer_text=answer.text,
            trace_id=trace_id,
            model_identifier=str(answer.model),
            prompt_tokens=answer.prompt_tokens.value if answer.prompt_tokens else None,
            completion_tokens=answer.completion_tokens.value if answer.completion_tokens else None,
            sources=[
                SourceReference(
                    source_id=chunk.source_id,
                    relevance_score=float(chunk.relevance_score),
                    excerpt=chunk.content[:200],
                )
                for chunk in self._evaluator.relevant_chunks(context)
            ],
        )
