"""
Traced decorator adapters for OpenTelemetry.

Changes from original:
- TracedRetriever: removed references to context.relevant_chunks and
  context.is_sufficient (policy concepts removed from domain).
  Now records raw min/max scores instead.
- TracedLLM: added model_identifier property forwarding (required by LLMPort).
"""

from __future__ import annotations

import logging

from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from domain.entities import Query, RetrievedContext
from domain.ports.retriever import RetrieverPort
from domain.value_objects import ModelIdentifier

logger = logging.getLogger(__name__)
tracer = trace.get_tracer("rag_system.retriever")


class TracedRetriever:
    """
    Decorates any RetrieverPort with OpenTelemetry tracing.
    Records raw retrieval metrics — policy evaluation is not tracing's concern.
    """

    def __init__(self, inner: RetrieverPort) -> None:
        self._inner = inner

    async def retrieve(self, query: Query, top_k: int = 5) -> RetrievedContext:
        with tracer.start_as_current_span(
            "retriever.retrieve",
            kind=trace.SpanKind.CLIENT,
        ) as span:
            span.set_attribute("query.id", query.id)
            span.set_attribute("query.length", len(query.text))
            span.set_attribute("retriever.top_k", top_k)
            if query.session_id:
                span.set_attribute("session.id", query.session_id)

            try:
                context = await self._inner.retrieve(query, top_k)

                span.set_attribute("retriever.chunks_returned", len(context.chunks))

                if context.chunks:
                    scores = [float(c.relevance_score) for c in context.chunks]
                    span.set_attribute("retriever.top_score", max(scores))
                    span.set_attribute("retriever.min_score", min(scores))

                span.set_status(Status(StatusCode.OK))
                return context

            except Exception as exc:
                span.set_status(Status(StatusCode.ERROR, str(exc)))
                span.record_exception(exc)
                raise


class TracedLLM:
    """
    Decorates any LLMPort with OpenTelemetry tracing.
    Forwards model_identifier so it satisfies LLMPort structurally.
    """

    def __init__(self, inner) -> None:
        self._inner = inner

    @property
    def model_identifier(self) -> ModelIdentifier:
        return self._inner.model_identifier

    async def generate(self, query, context, trace_id: str):
        with tracer.start_as_current_span(
            "llm.generate",
            kind=trace.SpanKind.CLIENT,
        ) as span:
            span.set_attribute("trace_id", trace_id)
            span.set_attribute("query.id", query.id)
            span.set_attribute("context.chunks", len(context.chunks))

            try:
                answer = await self._inner.generate(query, context, trace_id)

                if answer.total_tokens:
                    span.set_attribute("llm.total_tokens", answer.total_tokens.value)
                if answer.prompt_tokens:
                    span.set_attribute("llm.prompt_tokens", answer.prompt_tokens.value)
                if answer.completion_tokens:
                    span.set_attribute("llm.completion_tokens", answer.completion_tokens.value)

                span.set_attribute("llm.model", str(answer.model))
                span.set_status(Status(StatusCode.OK))
                return answer

            except Exception as exc:
                span.set_status(Status(StatusCode.ERROR, str(exc)))
                span.record_exception(exc)
                raise

    async def stream(self, query, context, trace_id: str):
        with tracer.start_as_current_span("llm.stream", kind=trace.SpanKind.CLIENT) as span:
            span.set_attribute("trace_id", trace_id)
            span.set_attribute("query.id", query.id)
            try:
                stream = await self._inner.stream(query, context, trace_id)
                span.set_status(Status(StatusCode.OK))
                return stream
            except Exception as exc:
                span.set_status(Status(StatusCode.ERROR, str(exc)))
                span.record_exception(exc)
                raise
