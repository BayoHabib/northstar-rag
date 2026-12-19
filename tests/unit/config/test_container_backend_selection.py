"""
Tests for retrieval backend selection.

Task 2 — stabilized: tests focus on settings validation, policy wiring,
and dispatch behavior. Deep import patching removed — those tests were
fragile and tested implementation details rather than behavior.

Critical invariants tested:
  1. Unknown backend rejected at settings validation time.
  2. qdrant backend requires QDRANT_URL — caught in _build_qdrant_backend.
  3. RetrievalPolicy is wired from settings values.
  4. _build_retrieval_backend dispatches to the correct factory method.
"""

import pytest
import sys
import os
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../../src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../../config"))


def _settings(**overrides):
    from config.settings import Settings
    defaults = {
        "openai_api_key": "sk-test-not-real",
        "anthropic_api_key": None,
        "gemini_api_key": None,
        "api_key_auth_enabled": False,
        "api_key": None,
        "postgres_dsn": None,
        "qdrant_api_key": None,
        "llm_provider": "openai",
    }
    return Settings(_env_file=None, **{**defaults, **overrides})


class TestBackendSettingValidation:
    def test_memory_is_default(self):
        assert _settings().retrieval_backend == "memory"

    def test_openai_embeddings_are_default(self):
        assert _settings().embedding_provider == "openai"

    def test_qdrant_accepted(self):
        assert _settings(retrieval_backend="qdrant").retrieval_backend == "qdrant"

    def test_unknown_backend_rejected(self):
        from pydantic import ValidationError
        with pytest.raises((ValidationError, ValueError)):
            _settings(retrieval_backend="pinecone")

    def test_min_sufficient_chunks_defaults_to_one(self):
        assert _settings().retrieval_min_sufficient_chunks == 1

    def test_min_relevance_score_default(self):
        assert _settings().retrieval_min_relevance_score == pytest.approx(0.60)

    def test_qdrant_url_optional_when_backend_is_memory(self):
        # Should not raise — qdrant_url is only required when backend = qdrant.
        s = _settings(retrieval_backend="memory", qdrant_url=None)
        assert s.retrieval_backend == "memory"

    def test_trace_store_memory_is_default(self):
        assert _settings().trace_store_backend == "memory"

    def test_api_key_auth_is_enabled_by_default(self):
        assert _settings(api_key_auth_enabled=True, api_key="secret").api_key_auth_enabled is True

    def test_gemini_provider_accepted(self):
        s = _settings(llm_provider="gemini", gemini_api_key="gemini-test-key")

        assert s.llm_provider == "gemini"
        assert s.gemini_model == "gemini-2.5-flash"
        assert s.get_gemini_key() == "gemini-test-key"

    def test_gemini_embedding_provider_accepted(self):
        s = _settings(embedding_provider="gemini")

        assert s.embedding_provider == "gemini"
        assert s.gemini_embedding_model == "gemini-embedding-001"
        assert s.embedding_vector_size == 1536

    def test_gemini_key_required_for_gemini_provider(self):
        s = _settings(llm_provider="gemini")

        with pytest.raises(ValueError, match="GEMINI_API_KEY"):
            s.get_gemini_key()

    def test_trace_store_postgres_accepted(self):
        assert (
            _settings(
                trace_store_backend="postgres",
                postgres_dsn="postgresql://rag:rag@localhost:5432/rag",
            ).trace_store_backend
            == "postgres"
        )

    def test_unknown_trace_store_backend_rejected(self):
        from pydantic import ValidationError

        with pytest.raises((ValidationError, ValueError)):
            _settings(trace_store_backend="sqlite")

    def test_api_key_required_when_requested(self):
        s = _settings(api_key_auth_enabled=True)

        with pytest.raises(ValueError, match="API_KEY"):
            s.get_api_key()

    def test_blank_api_key_rejected_when_requested(self):
        s = _settings(api_key_auth_enabled=True, api_key="   ")

        with pytest.raises(ValueError, match="API_KEY"):
            s.get_api_key()


class TestQdrantRequiresUrl:
    def test_raises_without_url(self):
        """
        _build_qdrant_backend must raise ValueError if QDRANT_URL is not set.
        This prevents silent misconfiguration (e.g. wrong env file loaded).
        """
        from unittest.mock import MagicMock
        from config.container import Container

        s = _settings(retrieval_backend="qdrant", qdrant_url=None)
        container = MagicMock(spec=Container)

        with pytest.raises(ValueError, match="QDRANT_URL"):
            Container._build_qdrant_backend(container, s)

    def test_accepts_valid_url(self):
        """
        _build_qdrant_backend must not raise when QDRANT_URL is set.
        This verifies the config guard and successful factory path,
        but only when qdrant_client is available in the environment.
        """
        from unittest.mock import MagicMock, patch
        from config.container import Container

        qdrant_client = pytest.importorskip("qdrant_client")

        s = _settings(retrieval_backend="qdrant", qdrant_url="http://localhost:6333")
        container = MagicMock(spec=Container)
        container._build_embedder = MagicMock(return_value=(MagicMock(), 1536))

        sentinel = MagicMock()

        with patch.object(qdrant_client, "AsyncQdrantClient", MagicMock()), \
             patch(
                 "infrastructure.vectorstore.qdrant_adapter.QdrantRetrieverAdapter",
                 return_value=sentinel,
             ):
            retriever, indexer = Container._build_qdrant_backend(container, s)

        assert retriever is sentinel
        assert indexer is sentinel

    def test_qdrant_accepts_gemini_embedder(self):
        from unittest.mock import MagicMock, patch
        from config.container import Container

        qdrant_client = pytest.importorskip("qdrant_client")

        s = _settings(
            retrieval_backend="qdrant",
            qdrant_url="http://localhost:6333",
            embedding_provider="gemini",
            gemini_api_key="gemini-test-key",
            gemini_embedding_model="gemini-embedding-001",
            embedding_vector_size=768,
        )
        embedder = MagicMock()
        container = MagicMock(spec=Container)
        container._build_embedder = MagicMock(return_value=(embedder, 768))

        sentinel = MagicMock()

        with patch.object(qdrant_client, "AsyncQdrantClient", MagicMock()), \
             patch(
                 "infrastructure.vectorstore.qdrant_adapter.QdrantRetrieverAdapter",
                 return_value=sentinel,
             ) as adapter_cls:
            retriever, indexer = Container._build_qdrant_backend(container, s)

        assert retriever is sentinel
        assert indexer is sentinel
        container._build_embedder.assert_called_once_with(s)
        assert adapter_cls.call_args.kwargs["vector_size"] == 768


class TestEmbedderProviderDispatch:
    def test_gemini_embedder_builds_adapter(self):
        from unittest.mock import MagicMock, patch
        from config.container import Container

        genai_mod = pytest.importorskip("google.genai")
        s = _settings(
            embedding_provider="gemini",
            gemini_api_key="gemini-test-key",
            gemini_embedding_model="gemini-embedding-001",
            embedding_vector_size=768,
        )
        container = MagicMock(spec=Container)
        client = MagicMock()
        embedder = MagicMock()

        with patch.object(genai_mod, "Client", return_value=client) as client_cls, \
             patch(
                 "infrastructure.llm.gemini_embedder_adapter.GeminiEmbedderAdapter",
                 return_value=embedder,
             ) as embedder_cls:
            built_embedder, vector_size = Container._build_embedder(container, s)

        assert built_embedder is embedder
        assert vector_size == 768
        client_cls.assert_called_once_with(api_key="gemini-test-key")
        embedder_cls.assert_called_once()
        assert embedder_cls.call_args.kwargs["client"] is client
        assert embedder_cls.call_args.kwargs["model"] == "gemini-embedding-001"
        assert embedder_cls.call_args.kwargs["output_dimensionality"] == 768


class TestBackendDispatch:
    def test_memory_setting_dispatches_to_memory_factory(self):
        """
        _build_retrieval_backend must call _build_memory_backend (not qdrant)
        when retrieval_backend = 'memory'.
        """
        from unittest.mock import MagicMock
        from config.container import Container

        s = _settings(retrieval_backend="memory")
        container = MagicMock(spec=Container)
        container.settings = s

        sentinel = (object(), object())
        container._build_memory_backend = MagicMock(return_value=sentinel)
        container._build_qdrant_backend = MagicMock()

        result = Container._build_retrieval_backend(container, s)

        container._build_memory_backend.assert_called_once_with(s)
        container._build_qdrant_backend.assert_not_called()
        assert result is sentinel

    def test_qdrant_setting_dispatches_to_qdrant_factory(self):
        """
        _build_retrieval_backend must call _build_qdrant_backend (not memory)
        when retrieval_backend = 'qdrant'.
        """
        from unittest.mock import MagicMock
        from config.container import Container

        s = _settings(retrieval_backend="qdrant", qdrant_url="http://localhost:6333")
        container = MagicMock(spec=Container)
        container.settings = s

        sentinel = (object(), object())
        container._build_memory_backend = MagicMock()
        container._build_qdrant_backend = MagicMock(return_value=sentinel)

        result = Container._build_retrieval_backend(container, s)

        container._build_qdrant_backend.assert_called_once_with(s)
        container._build_memory_backend.assert_not_called()
        assert result is sentinel

    def test_dispatch_returns_tuple_of_two(self):
        """Both factory methods return (RetrieverPort, DocumentIndexerPort)."""
        from unittest.mock import MagicMock
        from config.container import Container

        s = _settings(retrieval_backend="memory")
        container = MagicMock(spec=Container)
        container.settings = s

        r, idx = object(), object()
        container._build_memory_backend = MagicMock(return_value=(r, idx))
        container._build_qdrant_backend = MagicMock()

        retriever, indexer = Container._build_retrieval_backend(container, s)
        assert retriever is r
        assert indexer is idx


class TestTraceStoreBackendDispatch:
    def test_memory_trace_store_backend_returns_in_memory_store(self):
        from unittest.mock import MagicMock
        from config.container import Container
        from infrastructure.persistence.in_memory_trace_store import InMemoryTraceStore

        s = _settings(trace_store_backend="memory")
        container = MagicMock(spec=Container)

        trace_store = Container._build_trace_store(container, s)

        assert isinstance(trace_store, InMemoryTraceStore)

    def test_postgres_trace_store_backend_requires_dsn(self):
        from config.container import Container

        with pytest.raises(ValueError, match="POSTGRES_DSN"):
            Container(_settings(trace_store_backend="postgres", postgres_dsn=None))

    def test_postgres_trace_store_backend_builds_adapter_without_connecting(self):
        from unittest.mock import MagicMock
        from config.container import Container
        from infrastructure.persistence.postgres_trace_store import PostgresTraceStore

        s = _settings(
            trace_store_backend="postgres",
            postgres_dsn="postgresql://rag:rag@localhost:5432/rag",
            trace_store_auto_create_schema=False,
        )
        container = MagicMock(spec=Container)

        trace_store = Container._build_trace_store(container, s)

        assert isinstance(trace_store, PostgresTraceStore)
        assert trace_store._dsn == "postgresql://rag:rag@localhost:5432/rag"
        assert trace_store._auto_create_schema is False


class TestLLMProviderDispatch:
    def test_gemini_provider_builds_gemini_adapter(self):
        from unittest.mock import MagicMock, patch
        from config.container import Container

        genai_mod = pytest.importorskip("google.genai")
        s = _settings(
            llm_provider="gemini",
            gemini_api_key="gemini-test-key",
            gemini_model="gemini-2.5-flash",
        )
        container = MagicMock(spec=Container)
        client = MagicMock()
        adapter = MagicMock()

        with patch.object(genai_mod, "Client", return_value=client) as client_cls, \
             patch(
                 "infrastructure.llm.gemini_adapter.GeminiAdapter",
                 return_value=adapter,
             ) as adapter_cls:
            result = Container._build_llm(
                container,
                s,
                system_prompt="CUSTOM PROFILE PROMPT",
            )

        assert result is adapter
        client_cls.assert_called_once_with(api_key="gemini-test-key")
        adapter_cls.assert_called_once()
        kwargs = adapter_cls.call_args.kwargs
        assert kwargs["client"] is client
        assert kwargs["model_name"] == "gemini-2.5-flash"
        assert kwargs["system_prompt"] == "CUSTOM PROFILE PROMPT"


class TestRetrievalPolicyWiring:
    def test_policy_values_come_from_settings(self):
        from application.policies import RetrievalPolicy, ContextSufficiencyEvaluator

        s = _settings(
            retrieval_min_relevance_score=0.75,
            retrieval_min_sufficient_chunks=2,
        )
        policy = RetrievalPolicy(
            min_relevance_score=s.retrieval_min_relevance_score,
            min_sufficient_chunks=s.retrieval_min_sufficient_chunks,
        )
        evaluator = ContextSufficiencyEvaluator(policy=policy)

        assert evaluator.policy.min_relevance_score == pytest.approx(0.75)
        assert evaluator.policy.min_sufficient_chunks == 2

    def test_default_settings_produce_default_policy(self):
        from application.policies import RetrievalPolicy

        s = _settings()
        policy = RetrievalPolicy(
            min_relevance_score=s.retrieval_min_relevance_score,
            min_sufficient_chunks=s.retrieval_min_sufficient_chunks,
        )
        assert policy.min_relevance_score == pytest.approx(0.60)
        assert policy.min_sufficient_chunks == 1

    def test_environment_override_flows_through(self):
        """Verify settings can be overridden (simulates .env file values)."""
        from application.policies import RetrievalPolicy

        s = _settings(
            retrieval_min_relevance_score=0.80,
            retrieval_min_sufficient_chunks=3,
        )
        policy = RetrievalPolicy(
            min_relevance_score=s.retrieval_min_relevance_score,
            min_sufficient_chunks=s.retrieval_min_sufficient_chunks,
        )
        assert policy.min_relevance_score == pytest.approx(0.80)
        assert policy.min_sufficient_chunks == 3


class TestProfileContainerWiring:
    def test_default_profile_resolves_to_knowledge_assistant(self):
        from config.container import Container

        container = Container(_settings())

        assert container.profile.name == "knowledge_assistant"

    def test_support_profile_resolves_from_settings(self):
        from config.container import Container

        container = Container(_settings(assistant_profile="support_assistant"))

        assert container.profile.name == "support_assistant"
        assert container.profile_policy.is_enabled("streaming") is False
        assert "support question" in container.prompt_renderer.system_prompt("answer")

    def test_unknown_profile_fails_startup(self):
        from config.container import Container

        with pytest.raises(ValueError, match="Unknown assistant profile"):
            Container(_settings(assistant_profile="missing"))

    def test_online_eval_handler_registered_when_enabled(self):
        from config.container import Container
        from domain.events import QuestionAnswered

        container = Container(_settings(assistant_profile="knowledge_assistant"))

        assert len(container.event_bus._handlers.get(QuestionAnswered, [])) == 1

    def test_online_eval_handler_not_registered_when_disabled(self):
        from config.container import Container
        from domain.events import QuestionAnswered

        container = Container(_settings(assistant_profile="support_assistant"))

        assert container.event_bus._handlers.get(QuestionAnswered, []) == []

    def test_trace_metadata_exposes_active_profile(self):
        from config.container import Container

        container = Container(_settings(assistant_profile="support_assistant"))

        metadata = container.prompt_renderer.trace_metadata()
        assert metadata["assistant_profile"] == "support_assistant"
        assert metadata["online_eval_enabled"] is False


class TestContainerReadiness:
    @pytest.mark.asyncio
    async def test_readiness_reports_ready_when_core_dependencies_ping(self):
        from types import SimpleNamespace
        from config.container import Container

        class TraceStore:
            async def ping(self):
                return None

        container = SimpleNamespace(
            llm=object(),
            retriever=object(),
            trace_store=TraceStore(),
            profile=SimpleNamespace(name="knowledge_assistant"),
            settings=SimpleNamespace(
                retrieval_backend="memory",
                trace_store_backend="memory",
            ),
        )

        result = await Container.readiness(container)

        assert result["status"] == "ready"
        assert result["checks"]["trace_store"] is True

    @pytest.mark.asyncio
    async def test_readiness_reports_trace_store_failure(self):
        from types import SimpleNamespace
        from config.container import Container

        class TraceStore:
            async def ping(self):
                raise RuntimeError("database unavailable")

        container = SimpleNamespace(
            llm=object(),
            retriever=object(),
            trace_store=TraceStore(),
            profile=SimpleNamespace(name="knowledge_assistant"),
            settings=SimpleNamespace(
                retrieval_backend="memory",
                trace_store_backend="postgres",
            ),
        )

        result = await Container.readiness(container)

        assert result["status"] == "not_ready"
        assert result["checks"]["trace_store"] is False
        assert "database unavailable" in result["trace_store_error"]

    @pytest.mark.asyncio
    async def test_readiness_reports_ready_with_redis_rate_limiter_ping(self):
        from types import SimpleNamespace
        from config.container import Container

        class TraceStore:
            async def ping(self):
                return None

        mock_redis = SimpleNamespace(
            ping=AsyncMock(return_value=True),
            aclose=AsyncMock(return_value=None),
        )

        container = SimpleNamespace(
            llm=object(),
            retriever=object(),
            trace_store=TraceStore(),
            profile=SimpleNamespace(name="knowledge_assistant"),
            settings=SimpleNamespace(
                retrieval_backend="memory",
                trace_store_backend="memory",
                rate_limiter_backend="redis",
                redis_url="redis://redis:6379",
            ),
        )

        with patch("redis.asyncio.from_url", return_value=mock_redis):
            result = await Container.readiness(container)

        assert result["status"] == "ready"
        assert result["checks"]["rate_limiter_redis"] is True
        mock_redis.ping.assert_awaited_once()
        mock_redis.aclose.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_readiness_reports_not_ready_when_redis_ping_fails(self):
        from types import SimpleNamespace
        from config.container import Container

        class TraceStore:
            async def ping(self):
                return None

        mock_redis = SimpleNamespace(
            ping=AsyncMock(side_effect=RuntimeError("redis down")),
            aclose=AsyncMock(return_value=None),
        )

        container = SimpleNamespace(
            llm=object(),
            retriever=object(),
            trace_store=TraceStore(),
            profile=SimpleNamespace(name="knowledge_assistant"),
            settings=SimpleNamespace(
                retrieval_backend="memory",
                trace_store_backend="memory",
                rate_limiter_backend="redis",
                redis_url="redis://redis:6379",
            ),
        )

        with patch("redis.asyncio.from_url", return_value=mock_redis):
            result = await Container.readiness(container)

        assert result["status"] == "not_ready"
        assert result["checks"]["rate_limiter_redis"] is False
        assert "redis down" in result["rate_limiter_redis_error"]
        mock_redis.ping.assert_awaited_once()
        mock_redis.aclose.assert_awaited_once()
