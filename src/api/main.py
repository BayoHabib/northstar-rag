"""
FastAPI application factory.

create_app() is the composition root for the HTTP server:
- Initializes the DI container.
- Configures OpenTelemetry.
- Registers routers.
- Sets up lifespan (startup/shutdown hooks).
- Adds global exception handlers for unhandled errors.

Using an app factory (not a module-level `app = FastAPI()`) means:
- Tests can create isolated app instances with different settings.
- The container can be reset between test runs.
- Multiple app variants (e.g., minimal health-check app) are easy to create.
"""

from __future__ import annotations

import logging
import sys
from contextlib import asynccontextmanager
from typing import AsyncIterator

try:
    import structlog
except ModuleNotFoundError:  # pragma: no cover - defensive fallback
    structlog = None
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.middleware import (
    build_auth_middleware,
)
from api.routers import evaluation, ingestion, qa
from api.security_bootstrap import build_security_components
from api.system_routes import register_system_routes

logger = (
    structlog.get_logger(__name__)
    if structlog is not None
    else logging.getLogger(__name__)
)


def _configure_logging(log_level: str) -> None:
    level = getattr(logging, log_level.upper(), logging.INFO)

    if structlog is None:
        logging.basicConfig(
            level=level,
            format="%(asctime)s %(levelname)s %(name)s %(message)s",
        )
        return

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.dev.ConsoleRenderer()
            if sys.stderr.isatty()
            else structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
    )





@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Startup and shutdown hooks."""
    logger.info("RAG system starting up", env=app.state.container.settings.app_env)
    yield

    # Best-effort drain of in-flight fire-and-forget event handlers.
    event_bus = getattr(app.state.container, "event_bus", None)
    if event_bus is not None and hasattr(event_bus, "drain"):
        try:
            await event_bus.drain(timeout=2.0)
        except Exception as exc:  # pragma: no cover - defensive shutdown path
            logger.warning("Event bus drain failed during shutdown: %s", exc)

    # Close Redis rate limiter connection pool if applicable.
    rate_limiter = getattr(app.state, "rate_limiter", None)
    if rate_limiter is not None and hasattr(rate_limiter, "close"):
        try:
            await rate_limiter.close()
        except Exception as exc:  # pragma: no cover
            logger.warning("Rate limiter close failed during shutdown: %s", exc)

    logger.info("RAG system shutting down.")


def create_app(settings=None) -> FastAPI:
    from config.container import init_container, get_settings
    from config.settings import Settings

    resolved_settings: Settings = settings or get_settings()
    _configure_logging(resolved_settings.log_level)

    key_scopes, key_roles, rate_limiter = build_security_components(resolved_settings, logger)

    # Initialize DI container
    container = init_container(resolved_settings)

    # Configure telemetry BEFORE creating the app (instruments at startup)
    from infrastructure.tracing.otel_setup import configure_telemetry
    configure_telemetry(
        service_name=resolved_settings.service_name,
        otlp_endpoint=resolved_settings.otlp_endpoint,
        enable_console_exporter=resolved_settings.otel_console_exporter,
    )

    app = FastAPI(
        title="RAG System API",
        description="Production LLM/RAG system with clean hexagonal architecture.",
        version="0.1.0",
        lifespan=_lifespan,
        docs_url="/docs" if resolved_settings.api_docs_enabled else None,
        redoc_url="/redoc" if resolved_settings.api_docs_enabled else None,
        openapi_url="/openapi.json" if resolved_settings.api_docs_enabled else None,
    )

    # Store container on app state — routers access it via request.app.state
    app.state.container = container
    app.state.rate_limiter = rate_limiter  # stored for graceful shutdown (Redis close)

    # Instrument FastAPI with OTel AFTER app creation
    from infrastructure.tracing.otel_setup import instrument_fastapi
    instrument_fastapi(app)

    # Instrument FastAPI with Prometheus — exposes /metrics/prometheus
    try:
        from prometheus_fastapi_instrumentator import Instrumentator
        Instrumentator(
            should_group_status_codes=False,
            excluded_handlers=["/health", "/health/live", "/health/ready", "/health/version"],
        ).instrument(app).expose(app, endpoint="/metrics/prometheus", include_in_schema=False)
        logger.info("Prometheus instrumentation active at /metrics/prometheus")
    except ImportError:  # pragma: no cover
        logger.warning("prometheus-fastapi-instrumentator not installed; /metrics/prometheus unavailable")

    # CORS — explicit allowlists; wildcard ("*") is intentionally avoided.
    # Methods: only what the API actually uses (no DELETE/PUT/PATCH exposed to browsers).
    # Headers: only the headers the API reads or returns.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_allowed_origins,
        allow_credentials=bool(resolved_settings.cors_allowed_origins),
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "Authorization",
            "x-api-key",
            "x-tenant-id",
            "x-project-id",
        ],
    )

    extra_exempt: set[str] = set()
    if resolved_settings.api_docs_enabled:
        extra_exempt.update({"/docs", "/redoc", "/openapi.json"})

    if key_scopes:
        expected_tenant_id = (
            resolved_settings.api_tenant_id
            if resolved_settings.api_tenant_enforcement_enabled
            else None
        )
        app.middleware("http")(
            build_auth_middleware(
                key_scopes=key_scopes,
                rate_limiter=rate_limiter,
                rate_limit_window_seconds=resolved_settings.rate_limit_window_seconds,
                extra_exempt_paths=extra_exempt,
                expected_tenant_id=expected_tenant_id,
                tenant_header_name=resolved_settings.api_tenant_header_name,
                key_roles=key_roles,
            )
        )

    # Global exception handler for truly unexpected errors
    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.error("Unhandled exception", path=request.url.path, error=str(exc), exc_info=True)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An internal error occurred."},
        )

    register_system_routes(app, resolved_settings)

    # Register routers
    app.include_router(qa.router)
    app.include_router(ingestion.router)
    app.include_router(evaluation.router)

    logger.info("FastAPI app created", routes=len(app.routes))
    return app
