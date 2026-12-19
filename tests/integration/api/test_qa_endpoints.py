"""
API Integration Tests for Q&A endpoints.

Uses FastAPI's TestClient with dependency_overrides to inject
controlled use case stubs — no real LLM, no real vector store.

This tests:
- HTTP routing and method binding.
- Pydantic request validation.
- Schema serialization of responses.
- Domain exception → HTTP status code mapping.
- Correct dependency wiring.

These tests do NOT test:
- Use case logic (that's in test_answer_question.py).
- Infrastructure adapters (that's in tests/integration/infrastructure/).
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, MagicMock

from api.main import create_app
from api.dependencies import (
    get_answer_use_case,
    get_stream_use_case,
    get_feedback_use_case,
    get_ingest_use_case,
    get_retrieve_chunks_use_case,
    get_batch_eval_use_case,
    get_dataset_store,
)
from application.dtos import (
    AnswerQuestionResponse,
    IngestDocumentResponse,
    SourceReference,
    SubmitFeedbackResponse,
)
from domain.exceptions import (
    DomainError,
    GenerationError,
    IngestionError,
    InsufficientContextError,
    DocumentAlreadyExistsError,
)
from config.settings import Settings


# ---------------------------------------------------------------------------
# App fixture with stubbed container
# ---------------------------------------------------------------------------


def _minimal_settings(**overrides) -> Settings:
    """Settings that don't require real API keys."""
    defaults = {
        "app_env": "development",
        "llm_provider": "openai",
        "openai_api_key": "sk-test-key",   # fake — adapters won't be called
        "anthropic_api_key": None,
        "gemini_api_key": None,
        "api_key_auth_enabled": False,
        "api_key": None,
        "postgres_dsn": None,
        "qdrant_api_key": None,
        "otel_console_exporter": False,
        "otlp_endpoint": None,
    }
    return Settings(_env_file=None, **{**defaults, **overrides})


@pytest.fixture
def app():
    """
    Create a test app. The container is built but immediately overridden
    via FastAPI's dependency_overrides, so no real adapters are called.
    """
    return create_app(settings=_minimal_settings())


@pytest.fixture
def client(app):
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


# ---------------------------------------------------------------------------
# Helpers to build stub use cases
# ---------------------------------------------------------------------------


def _answer_use_case_stub(
    answer_text: str = "Paris is the capital of France.",
    trace_id: str = "test-trace-001",
    source_id: str = "doc-1",
    relevance: float = 0.88,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
):
    uc = MagicMock()
    uc.execute = AsyncMock(
        return_value=AnswerQuestionResponse(
            answer_text=answer_text,
            trace_id=trace_id,
            model_identifier="openai/gpt-4o",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            sources=[SourceReference(source_id=source_id, relevance_score=relevance, excerpt="...")],
        )
    )
    return uc


def _failing_answer_use_case(exc: Exception):
    uc = MagicMock()
    uc.execute = AsyncMock(side_effect=exc)
    return uc


# ---------------------------------------------------------------------------
# /qa/answer — happy path
# ---------------------------------------------------------------------------


class TestAnswerEndpoint:
    def test_valid_request_returns_200(self, app, client):
        stub = _answer_use_case_stub()
        app.dependency_overrides[get_answer_use_case] = lambda: stub

        resp = client.post("/qa/answer", json={"question": "What is the capital of France?"})

        assert resp.status_code == 200
        data = resp.json()
        assert data["answer_text"] == "Paris is the capital of France."
        assert data["trace_id"] == "test-trace-001"
        assert len(data["sources"]) == 1
        assert data["sources"][0]["source_id"] == "doc-1"
        assert data["sources"][0]["relevance_score"] == pytest.approx(0.88)

    def test_session_id_is_forwarded(self, app, client):
        captured = {}

        async def fake_execute(request):
            captured["session_id"] = request.session_id
            return AnswerQuestionResponse(
                answer_text="ok", trace_id="t1", sources=[]
            )

        uc = MagicMock()
        uc.execute = fake_execute
        app.dependency_overrides[get_answer_use_case] = lambda: uc

        client.post(
            "/qa/answer",
            json={"question": "Test?", "session_id": "session-xyz"},
        )

        assert captured["session_id"] == "session-xyz"

    def test_top_k_defaults_to_5(self, app, client):
        captured = {}

        async def fake_execute(request):
            captured["top_k"] = request.top_k
            return AnswerQuestionResponse(answer_text="ok", trace_id="t1", sources=[])

        uc = MagicMock()
        uc.execute = fake_execute
        app.dependency_overrides[get_answer_use_case] = lambda: uc

        client.post("/qa/answer", json={"question": "Test?"})
        assert captured["top_k"] == 5

    def test_custom_top_k_is_forwarded(self, app, client):
        captured = {}

        async def fake_execute(request):
            captured["top_k"] = request.top_k
            return AnswerQuestionResponse(answer_text="ok", trace_id="t1", sources=[])

        uc = MagicMock()
        uc.execute = fake_execute
        app.dependency_overrides[get_answer_use_case] = lambda: uc

        client.post("/qa/answer", json={"question": "Test?", "top_k": 10})
        assert captured["top_k"] == 10


# ---------------------------------------------------------------------------
# /qa/answer — validation errors (Pydantic, before use case is called)
# ---------------------------------------------------------------------------


class TestAnswerEndpointValidation:
    def test_empty_question_returns_422(self, app, client):
        resp = client.post("/qa/answer", json={"question": ""})
        assert resp.status_code == 422

    def test_missing_question_returns_422(self, app, client):
        resp = client.post("/qa/answer", json={})
        assert resp.status_code == 422

    def test_top_k_too_large_returns_422(self, app, client):
        resp = client.post("/qa/answer", json={"question": "Test?", "top_k": 99})
        assert resp.status_code == 422

    def test_top_k_zero_returns_422(self, app, client):
        resp = client.post("/qa/answer", json={"question": "Test?", "top_k": 0})
        assert resp.status_code == 422

    def test_whitespace_question_returns_422(self, app, client):
        resp = client.post("/qa/answer", json={"question": "   "})
        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# /qa/answer — domain exception → HTTP status code mapping
# ---------------------------------------------------------------------------


class TestAnswerEndpointDomainErrors:
    def test_insufficient_context_returns_422(self, app, client):
        stub = _failing_answer_use_case(
            InsufficientContextError("No relevant chunks found.")
        )
        app.dependency_overrides[get_answer_use_case] = lambda: stub

        resp = client.post("/qa/answer", json={"question": "Test?"})
        assert resp.status_code == 422
        assert "No relevant chunks" in resp.json()["detail"]

    def test_generation_error_returns_503(self, app, client):
        stub = _failing_answer_use_case(GenerationError("LLM timeout."))
        app.dependency_overrides[get_answer_use_case] = lambda: stub

        resp = client.post("/qa/answer", json={"question": "Test?"})
        assert resp.status_code == 503

    def test_unexpected_error_returns_500(self, app, client):
        stub = _failing_answer_use_case(RuntimeError("Unexpected crash."))
        app.dependency_overrides[get_answer_use_case] = lambda: stub

        resp = client.post("/qa/answer", json={"question": "Test?"})
        assert resp.status_code == 500
        # Must not leak internal error details in production-style response
        assert "Unexpected crash" not in resp.json().get("detail", "")


# ---------------------------------------------------------------------------
# /qa/feedback
# ---------------------------------------------------------------------------


class TestFeedbackEndpoint:
    def test_valid_feedback_returns_201(self, app, client):
        uc = MagicMock()
        uc.execute = AsyncMock(
            return_value=SubmitFeedbackResponse(trace_id="trace-001", accepted=True)
        )
        app.dependency_overrides[get_feedback_use_case] = lambda: uc

        resp = client.post(
            "/qa/feedback",
            json={"trace_id": "trace-001", "rating": 4, "comment": "Accurate answer."},
        )
        assert resp.status_code == 201
        assert resp.json()["accepted"] is True

    def test_rating_below_1_returns_422(self, app, client):
        resp = client.post(
            "/qa/feedback",
            json={"trace_id": "trace-001", "rating": 0},
        )
        assert resp.status_code == 422

    def test_rating_above_5_returns_422(self, app, client):
        resp = client.post(
            "/qa/feedback",
            json={"trace_id": "trace-001", "rating": 6},
        )
        assert resp.status_code == 422

    def test_feedback_enabled_for_support_profile(self):
        app = create_app(settings=_minimal_settings(assistant_profile="support_assistant"))
        uc = MagicMock()
        uc.execute = AsyncMock(
            return_value=SubmitFeedbackResponse(trace_id="trace-001", accepted=True)
        )
        app.dependency_overrides[get_feedback_use_case] = lambda: uc

        with TestClient(app, raise_server_exceptions=False) as client:
            resp = client.post(
                "/qa/feedback",
                json={"trace_id": "trace-001", "rating": 4},
            )

        assert resp.status_code == 201
        assert resp.json()["accepted"] is True

    def test_feedback_domain_error_is_mapped_to_http(self, app, client):
        uc = MagicMock()
        uc.execute = AsyncMock(side_effect=GenerationError("feedback pipeline unavailable"))
        app.dependency_overrides[get_feedback_use_case] = lambda: uc

        resp = client.post(
            "/qa/feedback",
            json={"trace_id": "trace-001", "rating": 4},
        )

        assert resp.status_code == 503
        assert "feedback pipeline unavailable" in resp.json()["detail"]


# ---------------------------------------------------------------------------
# /qa/stream profile feature gate
# ---------------------------------------------------------------------------


class TestStreamEndpointFeatureGate:
    def test_stream_disabled_for_support_profile_returns_404(self):
        app = create_app(settings=_minimal_settings(assistant_profile="support_assistant"))
        uc = MagicMock()
        uc.execute = AsyncMock()
        app.dependency_overrides[get_stream_use_case] = lambda: uc

        with TestClient(app, raise_server_exceptions=False) as client:
            resp = client.post("/qa/stream", json={"question": "Test?"})

        assert resp.status_code == 404
        uc.execute.assert_not_called()


class TestStreamEndpoint:
    def test_stream_success_returns_done_marker(self, app):
        async def _chunks():
            yield "hello"
            yield "world"

        uc = MagicMock()
        uc.execute = AsyncMock(return_value=_chunks())
        app.dependency_overrides[get_stream_use_case] = lambda: uc

        with TestClient(app, raise_server_exceptions=False) as client:
            resp = client.post("/qa/stream", json={"question": "Test?"})

        assert resp.status_code == 200
        assert "data: hello" in resp.text
        assert "data: world" in resp.text
        assert "data: [DONE]" in resp.text

    def test_stream_generator_failure_returns_error_marker(self, app):
        async def _chunks_then_fail():
            yield "partial"
            raise RuntimeError("stream disconnected")

        uc = MagicMock()
        uc.execute = AsyncMock(return_value=_chunks_then_fail())
        app.dependency_overrides[get_stream_use_case] = lambda: uc

        with TestClient(app, raise_server_exceptions=False) as client:
            resp = client.post("/qa/stream", json={"question": "Test?"})

        assert resp.status_code == 200
        assert "data: partial" in resp.text
        assert "data: [ERROR]" in resp.text


# ---------------------------------------------------------------------------
# API key auth
# ---------------------------------------------------------------------------


class TestApiKeyAuth:
    def test_answer_requires_api_key_when_auth_enabled(self):
        app = create_app(
            settings=_minimal_settings(
                api_key_auth_enabled=True,
                api_key="secret-test-key",
            )
        )
        stub = _answer_use_case_stub()
        app.dependency_overrides[get_answer_use_case] = lambda: stub

        with TestClient(app, raise_server_exceptions=False) as client:
            missing = client.post("/qa/answer", json={"question": "Test?"})
            wrong = client.post(
                "/qa/answer",
                json={"question": "Test?"},
                headers={"x-api-key": "wrong"},
            )
            correct = client.post(
                "/qa/answer",
                json={"question": "Test?"},
                headers={"x-api-key": "secret-test-key"},
            )

        assert missing.status_code == 401
        assert wrong.status_code == 401
        assert correct.status_code == 200
        assert correct.json()["trace_id"] == "test-trace-001"

    def test_health_and_docs_paths_are_exempt_from_api_key_auth(self):
        app = create_app(
            settings=_minimal_settings(
                api_key_auth_enabled=True,
                api_key="secret-test-key",
            )
        )
        app.state.container.readiness = AsyncMock(
            return_value={
                "status": "ready",
                "checks": {"llm": True, "retriever": True, "trace_store": True},
                "profile": "knowledge_assistant",
                "retrieval_backend": "memory",
                "trace_store_backend": "memory",
            }
        )

        with TestClient(app, raise_server_exceptions=False) as client:
            health = client.get("/health")
            live = client.get("/health/live")
            ready = client.get("/health/ready")
            version = client.get("/health/version")
            openapi = client.get("/openapi.json")

        assert health.status_code == 200
        assert live.status_code == 200
        assert ready.status_code == 200
        assert version.status_code == 200
        assert openapi.status_code == 200

    def test_tenant_header_is_required_and_validated_when_enforced(self):
        app = create_app(
            settings=_minimal_settings(
                api_key_auth_enabled=True,
                api_key="secret-test-key",
                api_tenant_enforcement_enabled=True,
                api_tenant_id="acme",
            )
        )
        stub = _answer_use_case_stub()
        app.dependency_overrides[get_answer_use_case] = lambda: stub

        with TestClient(app, raise_server_exceptions=False) as client:
            missing_tenant = client.post(
                "/qa/answer",
                json={"question": "Test?"},
                headers={"x-api-key": "secret-test-key"},
            )
            wrong_tenant = client.post(
                "/qa/answer",
                json={"question": "Test?"},
                headers={"x-api-key": "secret-test-key", "x-tenant-id": "other"},
            )
            correct_tenant = client.post(
                "/qa/answer",
                json={"question": "Test?"},
                headers={"x-api-key": "secret-test-key", "x-tenant-id": "acme"},
            )

        assert missing_tenant.status_code == 403
        assert wrong_tenant.status_code == 403
        assert correct_tenant.status_code == 200

    def test_docs_are_disabled_by_default_in_production(self):
        app = create_app(
            settings=_minimal_settings(
                app_env="production",
                api_key_auth_enabled=True,
                api_key="secret-test-key",
                cors_allowed_origins=["https://app.example.com"],
            )
        )

        with TestClient(app, raise_server_exceptions=False) as client:
            docs = client.get("/docs")
            openapi = client.get("/openapi.json")

        assert docs.status_code == 404
        assert openapi.status_code == 404

    def test_cors_uses_explicit_allowed_origins(self):
        app = create_app(
            settings=_minimal_settings(
                cors_allowed_origins=["https://client.example.com"],
            )
        )

        with TestClient(app, raise_server_exceptions=False) as client:
            resp = client.options(
                "/qa/answer",
                headers={
                    "Origin": "https://client.example.com",
                    "Access-Control-Request-Method": "POST",
                },
            )

        assert resp.headers["access-control-allow-origin"] == "https://client.example.com"

    def test_scoped_qa_key_cannot_access_ingestion_or_evaluation(self):
        app = create_app(
            settings=_minimal_settings(
                api_key_auth_enabled=True,
                api_key="admin-key",
                api_qa_key="qa-only-key",
            )
        )
        app.dependency_overrides[get_answer_use_case] = lambda: _answer_use_case_stub()

        ingest_uc = MagicMock()
        ingest_uc.execute = AsyncMock(
            return_value=IngestDocumentResponse(
                document_id="doc-001",
                source_uri="file://report.pdf",
                chunk_count=3,
            )
        )
        app.dependency_overrides[get_ingest_use_case] = lambda: ingest_uc

        dataset_store = MagicMock()
        dataset_store.list_datasets = AsyncMock(return_value=[])
        app.dependency_overrides[get_dataset_store] = lambda: dataset_store

        with TestClient(app, raise_server_exceptions=False) as client:
            qa_ok = client.post(
                "/qa/answer",
                json={"question": "Test?"},
                headers={"x-api-key": "qa-only-key"},
            )
            ingestion_forbidden = client.post(
                "/ingestion/documents",
                json={"content": "test", "source_uri": "file://doc.txt"},
                headers={"x-api-key": "qa-only-key"},
            )
            evaluation_forbidden = client.get(
                "/evaluation/datasets",
                headers={"x-api-key": "qa-only-key"},
            )

        assert qa_ok.status_code == 200
        assert ingestion_forbidden.status_code == 403
        assert evaluation_forbidden.status_code == 403

    def test_qa_scope_rate_limit_returns_429(self):
        app = create_app(
            settings=_minimal_settings(
                api_key_auth_enabled=True,
                api_key="admin-key",
                qa_rate_limit_per_minute=1,
                rate_limit_window_seconds=60,
            )
        )
        app.dependency_overrides[get_answer_use_case] = lambda: _answer_use_case_stub()

        with TestClient(app, raise_server_exceptions=False) as client:
            first = client.post(
                "/qa/answer",
                json={"question": "First"},
                headers={"x-api-key": "admin-key"},
            )
            second = client.post(
                "/qa/answer",
                json={"question": "Second"},
                headers={"x-api-key": "admin-key"},
            )

        assert first.status_code == 200
        assert second.status_code == 429
        assert second.headers.get("retry-after") == "60"

    def test_support_role_key_maps_to_qa_scope_only(self):
        app = create_app(
            settings=_minimal_settings(
                api_key_auth_enabled=True,
                api_key="admin-key",
                api_support_key="support-key",
            )
        )
        app.dependency_overrides[get_answer_use_case] = lambda: _answer_use_case_stub()

        ingest_uc = MagicMock()
        ingest_uc.execute = AsyncMock(
            return_value=IngestDocumentResponse(
                document_id="doc-001",
                source_uri="file://report.pdf",
                chunk_count=3,
            )
        )
        app.dependency_overrides[get_ingest_use_case] = lambda: ingest_uc

        with TestClient(app, raise_server_exceptions=False) as client:
            qa_ok = client.post(
                "/qa/answer",
                json={"question": "Test?"},
                headers={"x-api-key": "support-key"},
            )
            ingestion_forbidden = client.post(
                "/ingestion/documents",
                json={"content": "test", "source_uri": "file://doc.txt"},
                headers={"x-api-key": "support-key"},
            )

        assert qa_ok.status_code == 200
        assert ingestion_forbidden.status_code == 403

    def test_resource_aware_ingestion_requires_and_checks_project(self):
        app = create_app(
            settings=_minimal_settings(
                api_key_auth_enabled=True,
                api_key="admin-key",
                api_resource_enforcement_enabled=True,
                api_allowed_project_ids=["alpha"],
            )
        )
        ingest_uc = MagicMock()
        ingest_uc.execute = AsyncMock(
            return_value=IngestDocumentResponse(
                document_id="doc-001",
                source_uri="file://report.pdf",
                chunk_count=3,
            )
        )
        app.dependency_overrides[get_ingest_use_case] = lambda: ingest_uc

        with TestClient(app, raise_server_exceptions=False) as client:
            missing_project = client.post(
                "/ingestion/documents",
                json={"content": "test", "source_uri": "file://doc.txt"},
                headers={"x-api-key": "admin-key"},
            )
            wrong_project = client.post(
                "/ingestion/documents",
                json={"content": "test", "source_uri": "file://doc.txt"},
                headers={"x-api-key": "admin-key", "x-project-id": "beta"},
            )
            allowed_project = client.post(
                "/ingestion/documents",
                json={"content": "test", "source_uri": "file://doc.txt", "metadata": {}},
                headers={"x-api-key": "admin-key", "x-project-id": "alpha"},
            )

        assert missing_project.status_code == 403
        assert wrong_project.status_code == 403
        assert allowed_project.status_code == 201

        passed_request = ingest_uc.execute.await_args.args[0]
        assert passed_request.metadata["project_id"] == "alpha"

    def test_resource_aware_evaluation_checks_dataset_allowlist(self):
        app = create_app(
            settings=_minimal_settings(
                api_key_auth_enabled=True,
                api_key="admin-key",
                api_resource_enforcement_enabled=True,
                api_allowed_eval_dataset_ids=["golden-v1"],
            )
        )
        eval_uc = MagicMock()
        eval_uc.execute = AsyncMock(
            return_value=MagicMock(
                job_id="job-1",
                dataset_name="Golden",
                total_cases=10,
                completed=10,
                failed=0,
                average_scores={"faithfulness": 0.9},
                passed_quality_gate=True,
            )
        )
        app.dependency_overrides[get_batch_eval_use_case] = lambda: eval_uc

        with TestClient(app, raise_server_exceptions=False) as client:
            forbidden = client.post(
                "/evaluation/batch",
                json={"dataset_id": "other-dataset", "max_concurrency": 1},
                headers={"x-api-key": "admin-key"},
            )
            allowed = client.post(
                "/evaluation/batch",
                json={"dataset_id": "golden-v1", "max_concurrency": 1},
                headers={"x-api-key": "admin-key"},
            )

        assert forbidden.status_code == 403
        assert allowed.status_code == 200


# ---------------------------------------------------------------------------
# /ingestion/documents
# ---------------------------------------------------------------------------


class TestIngestionEndpoint:
    def test_valid_ingest_returns_201(self, app, client):
        uc = MagicMock()
        uc.execute = AsyncMock(
            return_value=IngestDocumentResponse(
                document_id="doc-001",
                source_uri="file://report.pdf",
                chunk_count=12,
            )
        )
        app.dependency_overrides[get_ingest_use_case] = lambda: uc

        resp = client.post(
            "/ingestion/documents",
            json={
                "content": "This is a long document about transformers.",
                "source_uri": "file://report.pdf",
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["document_id"] == "doc-001"
        assert data["chunk_count"] == 12

    def test_duplicate_document_returns_409(self, app, client):
        uc = MagicMock()
        uc.execute = AsyncMock(
            side_effect=DocumentAlreadyExistsError("file://report.pdf")
        )
        app.dependency_overrides[get_ingest_use_case] = lambda: uc

        resp = client.post(
            "/ingestion/documents",
            json={"content": "...", "source_uri": "file://report.pdf"},
        )
        assert resp.status_code == 409

    def test_missing_content_returns_422(self, app, client):
        resp = client.post(
            "/ingestion/documents",
            json={"source_uri": "file://report.pdf"},
        )
        assert resp.status_code == 422

    def test_ingestion_error_returns_503(self, app, client):
        uc = MagicMock()
        uc.execute = AsyncMock(side_effect=IngestionError("indexing backend unavailable"))
        app.dependency_overrides[get_ingest_use_case] = lambda: uc

        resp = client.post(
            "/ingestion/documents",
            json={"content": "doc", "source_uri": "file://doc.txt"},
        )

        assert resp.status_code == 503
        assert "indexing backend unavailable" in resp.json()["detail"]

    def test_ingestion_domain_error_returns_400(self, app, client):
        uc = MagicMock()
        uc.execute = AsyncMock(side_effect=DomainError("invalid ingest payload"))
        app.dependency_overrides[get_ingest_use_case] = lambda: uc

        resp = client.post(
            "/ingestion/documents",
            json={"content": "doc", "source_uri": "file://doc.txt"},
        )

        assert resp.status_code == 400
        assert "invalid ingest payload" in resp.json()["detail"]

    def test_retrieve_debug_domain_error_returns_422(self, app, client):
        uc = MagicMock()
        uc.execute = AsyncMock(side_effect=DomainError("retrieval failed"))
        app.dependency_overrides[get_retrieve_chunks_use_case] = lambda: uc

        resp = client.post(
            "/ingestion/retrieve-debug",
            json={"query_text": "test query", "top_k": 3},
        )

        assert resp.status_code == 422
        assert "retrieval failed" in resp.json()["detail"]


class TestEvaluationEndpoint:
    def test_batch_eval_value_error_returns_404(self, app, client):
        uc = MagicMock()
        uc.execute = AsyncMock(side_effect=ValueError("dataset not found"))
        app.dependency_overrides[get_batch_eval_use_case] = lambda: uc

        resp = client.post(
            "/evaluation/batch",
            json={"dataset_id": "missing", "max_concurrency": 1},
        )

        assert resp.status_code == 404
        assert "dataset not found" in resp.json()["detail"]

    def test_batch_eval_unexpected_error_returns_500(self, app, client):
        uc = MagicMock()
        uc.execute = AsyncMock(side_effect=RuntimeError("worker crashed"))
        app.dependency_overrides[get_batch_eval_use_case] = lambda: uc

        resp = client.post(
            "/evaluation/batch",
            json={"dataset_id": "golden", "max_concurrency": 1},
        )

        assert resp.status_code == 500
        assert "Batch evaluation failed" in resp.json()["detail"]


# ---------------------------------------------------------------------------
# /health
# ---------------------------------------------------------------------------


class TestHealthEndpoint:
    def test_health_returns_ok(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    def test_health_live_returns_alive(self, client):
        resp = client.get("/health/live")
        assert resp.status_code == 200
        assert resp.json()["status"] == "alive"

    def test_health_ready_returns_container_readiness(self, app, client):
        app.state.container.readiness = AsyncMock(
            return_value={
                "status": "ready",
                "checks": {"llm": True, "retriever": True, "trace_store": True},
                "profile": "knowledge_assistant",
                "retrieval_backend": "memory",
                "trace_store_backend": "memory",
            }
        )

        resp = client.get("/health/ready")

        assert resp.status_code == 200
        assert resp.json()["status"] == "ready"
        assert resp.json()["checks"]["trace_store"] is True

    def test_health_ready_returns_503_when_not_ready(self, app, client):
        app.state.container.readiness = AsyncMock(
            return_value={
                "status": "not_ready",
                "checks": {"llm": True, "retriever": True, "trace_store": False},
                "profile": "knowledge_assistant",
                "retrieval_backend": "memory",
                "trace_store_backend": "postgres",
            }
        )

        resp = client.get("/health/ready")

        assert resp.status_code == 503
        assert resp.json()["checks"]["trace_store"] is False

    def test_health_version_exposes_deployment_configuration(self, client):
        resp = client.get("/health/version")

        assert resp.status_code == 200
        data = resp.json()
        assert data["assistant_profile"] == "knowledge_assistant"
        assert data["retrieval_backend"] == "memory"
        assert data["trace_store_backend"] == "memory"


class TestMetricsEndpoint:
    def test_metrics_returns_kpi_payload(self, app, client):
        app.dependency_overrides[get_answer_use_case] = lambda: _answer_use_case_stub()

        ok_resp = client.post("/qa/answer", json={"question": "Test?"})
        bad_resp = client.post("/qa/answer", json={"question": ""})
        metrics_resp = client.get("/metrics")

        assert ok_resp.status_code == 200
        assert bad_resp.status_code == 422
        assert metrics_resp.status_code == 200

        data = metrics_resp.json()
        assert "latency_p95_ms" in data
        assert "error_rate" in data
        assert "request_count" in data
        assert "cost_per_request_usd" in data
        assert "cost_cumulative_usd_persisted" in data
        assert "cost_window_usd" in data
        assert "quality_rag" in data
        assert "grounded_context_rate" in data["quality_rag"]
        assert "avg_sources_per_answer" in data["quality_rag"]

    def test_answer_with_tokens_keeps_response_contract(self, app, client):
        app.dependency_overrides[get_answer_use_case] = lambda: _answer_use_case_stub(
            prompt_tokens=1000,
            completion_tokens=500,
        )

        resp = client.post("/qa/answer", json={"question": "Token-cost path"})

        assert resp.status_code == 200
        data = resp.json()
        assert data["answer_text"]
        assert data["trace_id"]
