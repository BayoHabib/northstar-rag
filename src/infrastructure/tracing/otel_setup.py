"""
OpenTelemetry bootstrap.

Call configure_telemetry() once at application startup, before the
FastAPI app is created. Everything after that is automatic for HTTP spans,
and explicit via TracedRetriever / TracedLLM decorators for adapter spans.

This file is the ONLY place in the codebase where OTel SDK setup happens.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def configure_telemetry(
    service_name: str,
    otlp_endpoint: str | None = None,
    enable_console_exporter: bool = False,
) -> None:
    """
    Initializes OpenTelemetry tracing for the service.

    Args:
        service_name: Identifies this service in traces (e.g. "rag-api").
        otlp_endpoint: OTLP gRPC endpoint (e.g. "http://otel-collector:4317").
                       If None, tracing is a no-op unless console exporter enabled.
        enable_console_exporter: Useful for local development.
    """
    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource, SERVICE_NAME
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
    except ModuleNotFoundError:
        logger.warning("OpenTelemetry SDK not installed. Telemetry disabled.")
        return

    resource = Resource.create({SERVICE_NAME: service_name})
    provider = TracerProvider(resource=resource)

    if otlp_endpoint:
        try:
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
                OTLPSpanExporter,
            )
            otlp_exporter = OTLPSpanExporter(endpoint=otlp_endpoint)
            provider.add_span_processor(BatchSpanProcessor(otlp_exporter))
            logger.info("OTel OTLP exporter configured: %s", otlp_endpoint)
        except ImportError:
            logger.warning(
                "opentelemetry-exporter-otlp not installed. OTLP export disabled."
            )

    if enable_console_exporter:
        provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
        logger.info("OTel console exporter enabled.")

    trace.set_tracer_provider(provider)
    logger.info("OpenTelemetry configured for service: %s", service_name)


def instrument_fastapi(app) -> None:
    """
    Instruments a FastAPI app with automatic HTTP span generation.
    Call after configure_telemetry() and after app creation.
    """
    try:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        FastAPIInstrumentor.instrument_app(app)
        logger.info("FastAPI OTel instrumentation enabled.")
    except ImportError:
        logger.warning(
            "opentelemetry-instrumentation-fastapi not installed. "
            "HTTP spans will not be generated automatically."
        )
