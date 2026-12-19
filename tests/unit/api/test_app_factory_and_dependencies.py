from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from api.dependencies import (
    get_answer_use_case,
    get_batch_eval_use_case,
    get_dataset_store,
    get_feedback_use_case,
    get_ingest_use_case,
    get_retrieve_chunks_use_case,
    get_stream_use_case,
    require_feedback_enabled,
    require_streaming_enabled,
)
from api.main import create_app
from api.middleware.auth import is_auth_exempt
from application.profiles import ProfileFeatureDisabledError
from config.settings import Settings


def _settings(**overrides) -> Settings:
    defaults = {
        "app_env": "development",
        "log_level": "INFO",
        "service_name": "rag-system",
        "assistant_profile": "knowledge_assistant",
        "cors_allowed_origins": ["https://client.example.com"],
        "expose_api_docs": False,
        "api_key_auth_enabled": False,
        "api_key": None,
        "llm_provider": "openai",
        "openai_api_key": "sk-test-key",
        "anthropic_api_key": None,
        "gemini_api_key": None,
        "qdrant_api_key": None,
        "postgres_dsn": None,
        "otlp_endpoint": None,
        "otel_console_exporter": False,
    }
    return Settings(_env_file=None, **{**defaults, **overrides})


def _fake_container(settings: Settings | None = None) -> SimpleNamespace:
    current_settings = settings or _settings()
    return SimpleNamespace(
        settings=current_settings,
        event_bus=SimpleNamespace(drain=AsyncMock()),
        readiness=AsyncMock(
            return_value={
                "status": "ready",
                "checks": {"llm": True, "retriever": True, "trace_store": True},
                "profile": "knowledge_assistant",
                "retrieval_backend": current_settings.retrieval_backend,
                "trace_store_backend": current_settings.trace_store_backend,
            }
        ),
        profile=SimpleNamespace(name=current_settings.assistant_profile),
        profile_policy=MagicMock(),
        answer_use_case=object(),
        stream_use_case=object(),
        ingest_use_case=object(),
        retrieve_chunks_use_case=object(),
        feedback_use_case=object(),
        batch_eval_use_case=object(),
        dataset_store=object(),
    )


def _request_with_container(container) -> SimpleNamespace:
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(container=container)))


class TestAppFactory:
    def test_create_app_wires_container_telemetry_and_docs_flags(self):
        settings = _settings(expose_api_docs=True)
        container = _fake_container(settings)

        with patch("config.container.init_container", return_value=container) as init_container, \
             patch("infrastructure.tracing.otel_setup.configure_telemetry") as configure_telemetry, \
             patch("infrastructure.tracing.otel_setup.instrument_fastapi") as instrument_fastapi:
            app = create_app(settings=settings)

        assert app.state.container is container
        assert app.docs_url == "/docs"
        assert app.openapi_url == "/openapi.json"
        init_container.assert_called_once_with(settings)
        configure_telemetry.assert_called_once_with(
            service_name="rag-system",
            otlp_endpoint=None,
            enable_console_exporter=False,
        )
        instrument_fastapi.assert_called_once_with(app)

    def test_create_app_disables_docs_in_production_by_default(self):
        settings = _settings(app_env="production", expose_api_docs=False, api_key_auth_enabled=True, api_key="sk-test-prod-key")
        container = _fake_container(settings)

        with patch("config.container.init_container", return_value=container), \
             patch("infrastructure.tracing.otel_setup.configure_telemetry"), \
             patch("infrastructure.tracing.otel_setup.instrument_fastapi"):
            app = create_app(settings=settings)

        assert app.docs_url is None
        assert app.openapi_url is None

    def test_api_key_middleware_protects_non_exempt_routes(self):
        settings = _settings(api_key_auth_enabled=True, api_key="secret-key", expose_api_docs=True)
        container = _fake_container(settings)

        with patch("config.container.init_container", return_value=container), \
             patch("infrastructure.tracing.otel_setup.configure_telemetry"), \
             patch("infrastructure.tracing.otel_setup.instrument_fastapi"):
            app = create_app(settings=settings)

        with TestClient(app, raise_server_exceptions=False) as client:
            unauthorized = client.post("/qa/answer", json={"question": "Test?"})
            health = client.get("/health")
            docs = client.get("/docs")

        assert unauthorized.status_code == 401
        assert health.status_code == 200
        assert docs.status_code == 200

    def test_shutdown_drains_event_bus(self):
        settings = _settings()
        container = _fake_container(settings)

        with patch("config.container.init_container", return_value=container), \
             patch("infrastructure.tracing.otel_setup.configure_telemetry"), \
             patch("infrastructure.tracing.otel_setup.instrument_fastapi"):
            app = create_app(settings=settings)

        with TestClient(app, raise_server_exceptions=False):
            pass

        container.event_bus.drain.assert_awaited_once_with(timeout=2.0)

    def test_auth_exempt_matches_health_and_docs_subpaths(self):
        assert is_auth_exempt("/health") is True
        assert is_auth_exempt("/health/ready") is True
        assert is_auth_exempt("/docs/oauth2-redirect") is True
        assert is_auth_exempt("/qa/answer") is False


class TestDependencyProviders:
    def test_use_case_getters_return_container_members(self):
        container = _fake_container()
        request = _request_with_container(container)

        assert get_answer_use_case(request) is container.answer_use_case
        assert get_stream_use_case(request) is container.stream_use_case
        assert get_ingest_use_case(request) is container.ingest_use_case
        assert get_retrieve_chunks_use_case(request) is container.retrieve_chunks_use_case
        assert get_feedback_use_case(request) is container.feedback_use_case
        assert get_batch_eval_use_case(request) is container.batch_eval_use_case
        assert get_dataset_store(request) is container.dataset_store

    def test_require_streaming_enabled_delegates_to_profile_policy(self):
        container = _fake_container()
        request = _request_with_container(container)

        require_streaming_enabled(request)

        container.profile_policy.require_enabled.assert_called_once_with("streaming")

    def test_require_feedback_enabled_raises_404_when_profile_disables_feature(self):
        container = _fake_container()
        container.profile_policy.require_enabled.side_effect = ProfileFeatureDisabledError(
            "support_assistant",
            "feedback",
        )
        request = _request_with_container(container)

        with pytest.raises(HTTPException) as exc_info:
            require_feedback_enabled(request)

        assert exc_info.value.status_code == 404
        assert exc_info.value.detail == "Feature not available for active assistant profile."