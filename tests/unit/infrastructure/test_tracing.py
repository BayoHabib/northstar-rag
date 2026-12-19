from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from domain.entities import GeneratedAnswer, Query, RetrievedChunk, RetrievedContext
from domain.value_objects import ModelIdentifier, RelevanceScore, TokenCount
from infrastructure.tracing.otel_setup import configure_telemetry, instrument_fastapi
from infrastructure.tracing.traced_adapters import TracedLLM, TracedRetriever


def _make_query() -> Query:
    return Query(text="What is the return policy?", session_id="session-42")


def _make_context(query: Query | None = None) -> RetrievedContext:
    current_query = query or _make_query()
    return RetrievedContext(
        query=current_query,
        chunks=[
            RetrievedChunk(
                content="Returns are accepted within 30 days.",
                source_id="policy-returns",
                relevance_score=RelevanceScore(0.9),
            ),
            RetrievedChunk(
                content="Refunds are issued after inspection.",
                source_id="policy-refunds",
                relevance_score=RelevanceScore(0.6),
            ),
        ],
    )


def _make_answer(query: Query, context: RetrievedContext) -> GeneratedAnswer:
    return GeneratedAnswer(
        text="You can return items within 30 days.",
        query=query,
        context=context,
        model=ModelIdentifier(provider="openai", name="gpt-4o"),
        trace_id="trace-123",
        prompt_tokens=TokenCount(10),
        completion_tokens=TokenCount(5),
    )


class _FakeSpan:
    def __init__(self) -> None:
        self.attributes: dict[str, object] = {}
        self.status = None
        self.recorded_exception = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def set_attribute(self, key: str, value: object) -> None:
        self.attributes[key] = value

    def set_status(self, status) -> None:
        self.status = status

    def record_exception(self, exc: Exception) -> None:
        self.recorded_exception = exc


class _FakeTracer:
    def __init__(self) -> None:
        self.spans: list[tuple[str, object, _FakeSpan]] = []

    def start_as_current_span(self, name: str, kind=None):
        span = _FakeSpan()
        self.spans.append((name, kind, span))
        return span


class TestTracedRetriever:
    @pytest.mark.asyncio
    async def test_retrieve_records_metrics_and_session_attributes(self):
        fake_tracer = _FakeTracer()
        query = _make_query()
        context = _make_context(query)
        inner = AsyncMock()
        inner.retrieve.return_value = context

        with patch("infrastructure.tracing.traced_adapters.tracer", fake_tracer):
            traced = TracedRetriever(inner)
            result = await traced.retrieve(query, top_k=7)

        assert result is context
        inner.retrieve.assert_awaited_once_with(query, 7)
        span = fake_tracer.spans[0][2]
        assert span.attributes["query.id"] == query.id
        assert span.attributes["query.length"] == len(query.text)
        assert span.attributes["retriever.top_k"] == 7
        assert span.attributes["session.id"] == "session-42"
        assert span.attributes["retriever.chunks_returned"] == 2
        assert span.attributes["retriever.top_score"] == pytest.approx(0.9)
        assert span.attributes["retriever.min_score"] == pytest.approx(0.6)

    @pytest.mark.asyncio
    async def test_retrieve_records_exception_and_re_raises(self):
        fake_tracer = _FakeTracer()
        query = _make_query()
        inner = AsyncMock()
        inner.retrieve.side_effect = RuntimeError("retriever failed")

        with patch("infrastructure.tracing.traced_adapters.tracer", fake_tracer):
            traced = TracedRetriever(inner)
            with pytest.raises(RuntimeError, match="retriever failed"):
                await traced.retrieve(query)

        span = fake_tracer.spans[0][2]
        assert span.recorded_exception is not None
        assert "retriever failed" in str(span.recorded_exception)


class TestTracedLLM:
    @pytest.mark.asyncio
    async def test_generate_forwards_model_identifier_and_token_metrics(self):
        fake_tracer = _FakeTracer()
        query = _make_query()
        context = _make_context(query)
        inner = MagicMock()
        inner.model_identifier = ModelIdentifier(provider="openai", name="gpt-4o")
        inner.generate = AsyncMock(return_value=_make_answer(query, context))

        with patch("infrastructure.tracing.traced_adapters.tracer", fake_tracer):
            traced = TracedLLM(inner)
            result = await traced.generate(query, context, "trace-123")

        assert traced.model_identifier == inner.model_identifier
        assert result.trace_id == "trace-123"
        span = fake_tracer.spans[0][2]
        assert span.attributes["trace_id"] == "trace-123"
        assert span.attributes["context.chunks"] == 2
        assert span.attributes["llm.total_tokens"] == 15
        assert span.attributes["llm.prompt_tokens"] == 10
        assert span.attributes["llm.completion_tokens"] == 5
        assert span.attributes["llm.model"] == "openai/gpt-4o"

    @pytest.mark.asyncio
    async def test_stream_records_exception_and_re_raises(self):
        fake_tracer = _FakeTracer()
        query = _make_query()
        context = _make_context(query)
        inner = MagicMock()
        inner.model_identifier = ModelIdentifier(provider="openai", name="gpt-4o")
        inner.stream = AsyncMock(side_effect=RuntimeError("stream failed"))

        with patch("infrastructure.tracing.traced_adapters.tracer", fake_tracer):
            traced = TracedLLM(inner)
            with pytest.raises(RuntimeError, match="stream failed"):
                await traced.stream(query, context, "trace-123")

        span = fake_tracer.spans[0][2]
        assert span.recorded_exception is not None
        assert "stream failed" in str(span.recorded_exception)


class TestOtelSetup:
    def test_configure_telemetry_wires_exporters_and_provider(self):
        pytest.importorskip("opentelemetry.sdk.trace")

        provider = MagicMock()
        resource = object()
        exporter = object()
        processor = object()
        console_exporter = object()
        console_processor = object()

        with patch("opentelemetry.sdk.resources.Resource.create", return_value=resource) as create_resource, \
             patch("opentelemetry.sdk.trace.TracerProvider", return_value=provider), \
             patch("opentelemetry.exporter.otlp.proto.grpc.trace_exporter.OTLPSpanExporter", return_value=exporter) as otlp_cls, \
             patch("opentelemetry.sdk.trace.export.BatchSpanProcessor", side_effect=[processor, console_processor]) as processor_cls, \
             patch("opentelemetry.sdk.trace.export.ConsoleSpanExporter", return_value=console_exporter), \
             patch("opentelemetry.trace.set_tracer_provider") as set_provider:
            configure_telemetry(
                service_name="rag-api",
                otlp_endpoint="http://otel-collector:4317",
                enable_console_exporter=True,
            )

        create_resource.assert_called_once()
        otlp_cls.assert_called_once_with(endpoint="http://otel-collector:4317")
        assert processor_cls.call_count == 2
        assert provider.add_span_processor.call_count == 2
        set_provider.assert_called_once_with(provider)

    def test_instrument_fastapi_invokes_fastapi_instrumentor(self):
        pytest.importorskip("opentelemetry.instrumentation.fastapi")

        app = object()
        with patch(
            "opentelemetry.instrumentation.fastapi.FastAPIInstrumentor.instrument_app"
        ) as instrument_app:
            instrument_fastapi(app)

        instrument_app.assert_called_once_with(app)