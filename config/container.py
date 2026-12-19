"""
Dependency Injection Container — composition root.

Changes from original:
- Refactor 1: IngestDocumentUseCase now takes indexer=DocumentIndexerPort
  (was: retriever= with hidden getattr convention).
- Refactor 2: OnlineEvalEventHandler now receives trace_store=.
- Refactor 4: _build_retrieval_backend() replaces inline HaystackAdapter wiring.
  RETRIEVAL_BACKEND setting selects memory or qdrant explicitly.
- Refactor 5: RetrievalPolicy + ContextSufficiencyEvaluator built from settings
  and injected into all three answering use cases.
- Profiles: ASSISTANT_PROFILE selects prompting and feature availability.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from functools import lru_cache

from config.settings import Settings

logger = logging.getLogger(__name__)


class _MissingDependencyLLM:
    """Fallback LLM adapter used only when optional provider deps are absent."""

    def __init__(self, provider: str, dependency: str) -> None:
        from domain.value_objects import ModelIdentifier
        self._provider = provider
        self._dependency = dependency
        self._model_identifier = ModelIdentifier(provider=provider, name="unavailable")

    @property
    def model_identifier(self):
        return self._model_identifier

    async def generate(self, query, context, trace_id):
        raise RuntimeError(
            f"LLM provider '{self._provider}' requires optional dependency '{self._dependency}'."
        )

    async def stream(self, query, context, trace_id):
        raise RuntimeError(
            f"LLM provider '{self._provider}' requires optional dependency '{self._dependency}'."
        )
        yield  # pragma: no cover


class _MissingDependencyRetrieverIndexer:
    """Fallback retriever/indexer used only when optional retrieval deps are absent."""

    def __init__(self, backend: str, dependency: str) -> None:
        self._backend = backend
        self._dependency = dependency

    async def retrieve(self, query, top_k: int = 5):
        raise RuntimeError(
            f"Retrieval backend '{self._backend}' requires optional dependency '{self._dependency}'."
        )

    async def index(self, document):
        raise RuntimeError(
            f"Retrieval backend '{self._backend}' requires optional dependency '{self._dependency}'."
        )


class _NoOpEvalStore:
    async def save_job(self, job) -> None:
        return None

    async def load_job(self, job_id: str):
        return None

    async def save_result(self, result) -> None:
        return None

    async def get_result(self, trace_id: str):
        return None

    async def list_results(self, limit: int = 100, offset: int = 0):
        return []


class _NoOpDatasetStore:
    async def load_dataset(self, dataset_name: str):
        raise RuntimeError("Dataset store unavailable because optional evaluation dependencies are missing.")


class _NoOpEvalOrchestrator:
    async def evaluate(self, case):
        raise RuntimeError("Evaluation unavailable because optional judge dependencies are missing.")


@dataclass
class Container:
    settings: Settings

    # Ports (adapters)
    retriever: object = field(init=False)
    llm: object = field(init=False)
    trace_store: object = field(init=False)
    event_bus: object = field(init=False)
    document_store: object = field(init=False)
    dataset_store: object = field(init=False)
    eval_store: object = field(init=False)
    eval_orchestrator: object = field(init=False)
    profile: object = field(init=False)
    profile_policy: object = field(init=False)
    prompt_renderer: object = field(init=False)

    # Use cases
    answer_use_case: object = field(init=False)
    stream_use_case: object = field(init=False)
    ingest_use_case: object = field(init=False)
    retrieve_chunks_use_case: object = field(init=False)
    feedback_use_case: object = field(init=False)
    batch_eval_use_case: object = field(init=False)

    def __post_init__(self) -> None:
        self._build()

    def _build(self) -> None:
        s = self.settings

        from infrastructure.persistence.in_memory_event_bus import InMemoryEventBus

        self.trace_store = self._build_trace_store(s)
        self.event_bus = InMemoryEventBus(fire_and_forget=True)

        self.profile = self._build_profile(s)
        from application.profiles import ProfilePolicy, PromptRenderer
        self.profile_policy = ProfilePolicy(self.profile)
        self.prompt_renderer = PromptRenderer(self.profile)
        self.llm = self._build_llm(
            s,
            system_prompt=self.prompt_renderer.system_prompt(use_case="answer"),
        )

        # Refactor 4: single explicit backend selection.
        # Returns (RetrieverPort, DocumentIndexerPort) — same adapter instance
        # for all current backends (temporary, documented decision).
        raw_retriever, raw_indexer = self._build_retrieval_backend(s)

        from infrastructure.tracing.traced_adapters import TracedRetriever, TracedLLM
        self.retriever = TracedRetriever(raw_retriever)
        self.llm = TracedLLM(self.llm)

        self.document_store = self._build_document_store()
        self.dataset_store, self.eval_store, self.eval_orchestrator = (
            self._build_eval_infrastructure(s)
        )

        # Refactor 5: policy and evaluator built from settings.
        from application.policies import RetrievalPolicy, ContextSufficiencyEvaluator
        retrieval_policy = RetrievalPolicy(
            min_relevance_score=s.retrieval_min_relevance_score,
            min_sufficient_chunks=s.retrieval_min_sufficient_chunks,
        )
        sufficiency_evaluator = ContextSufficiencyEvaluator(policy=retrieval_policy)

        from application.answer_question import AnswerQuestionUseCase
        from application.ingest_document import IngestDocumentUseCase
        from application.secondary_use_cases import (
            RetrieveChunksUseCase,
            StreamAnswerUseCase,
            SubmitFeedbackUseCase,
        )
        from evaluation.batch_eval import BatchEvaluationUseCase

        self.answer_use_case = AnswerQuestionUseCase(
            retriever=self.retriever,
            llm=self.llm,
            trace_store=self.trace_store,
            event_bus=self.event_bus,
            sufficiency_evaluator=sufficiency_evaluator,
            trace_metadata=self.prompt_renderer.trace_metadata(),
        )
        self.stream_use_case = StreamAnswerUseCase(
            retriever=self.retriever,
            llm=self.llm,
            trace_store=self.trace_store,
            event_bus=self.event_bus,
            sufficiency_evaluator=sufficiency_evaluator,
            trace_metadata=self.prompt_renderer.trace_metadata(),
        )
        # Refactor 1: indexer= replaces retriever= (was hidden getattr convention).
        self.ingest_use_case = IngestDocumentUseCase(
            document_store=self.document_store,
            indexer=raw_indexer,
            event_bus=self.event_bus,
        )
        self.retrieve_chunks_use_case = RetrieveChunksUseCase(
            retriever=self.retriever,
            sufficiency_evaluator=sufficiency_evaluator,
        )
        self.feedback_use_case = SubmitFeedbackUseCase(
            trace_store=self.trace_store,
            event_bus=self.event_bus,
        )
        self.batch_eval_use_case = BatchEvaluationUseCase(
            orchestrator=self.eval_orchestrator,
            dataset_store=self.dataset_store,
            eval_store=self.eval_store,
            quality_thresholds=s.eval_quality_thresholds,
        )

        self._register_event_handlers()
        logger.info(
            "Container built | backend=%s profile=%s",
            s.retrieval_backend,
            self.profile.name,
        )

    def _build_profile(self, s: Settings):
        from application.profiles import default_profile_registry

        return default_profile_registry().get(s.assistant_profile)

    def _build_trace_store(self, s: Settings):
        if s.trace_store_backend == "postgres":
            from infrastructure.persistence.postgres_trace_store import PostgresTraceStore

            return PostgresTraceStore(
                dsn=s.get_postgres_dsn(),
                auto_create_schema=s.trace_store_auto_create_schema,
            )

        from infrastructure.persistence.in_memory_trace_store import InMemoryTraceStore

        return InMemoryTraceStore()

    async def readiness(self) -> dict:
        checks = {
            "llm": not isinstance(self.llm._inner, _MissingDependencyLLM)
            if hasattr(self.llm, "_inner")
            else not isinstance(self.llm, _MissingDependencyLLM),
            "retriever": not isinstance(
                self.retriever._inner, _MissingDependencyRetrieverIndexer
            )
            if hasattr(self.retriever, "_inner")
            else not isinstance(self.retriever, _MissingDependencyRetrieverIndexer),
            "trace_store": True,
        }

        trace_error = None
        if hasattr(self.trace_store, "ping"):
            try:
                await self.trace_store.ping()
            except Exception as exc:
                checks["trace_store"] = False
                trace_error = str(exc)

        redis_error = None
        rate_limiter_backend = getattr(self.settings, "rate_limiter_backend", "memory")
        if rate_limiter_backend == "redis":
            checks["rate_limiter_redis"] = True
            redis_client = None
            try:
                import redis.asyncio as aioredis

                redis_url = getattr(self.settings, "redis_url", None)
                redis_client = aioredis.from_url(redis_url, decode_responses=False)
                await redis_client.ping()
            except Exception as exc:
                checks["rate_limiter_redis"] = False
                redis_error = str(exc)
            finally:
                if redis_client is not None:
                    await redis_client.aclose()

        ready = all(checks.values())
        response = {
            "status": "ready" if ready else "not_ready",
            "checks": checks,
            "profile": self.profile.name,
            "retrieval_backend": self.settings.retrieval_backend,
            "trace_store_backend": self.settings.trace_store_backend,
        }
        if trace_error:
            response["trace_store_error"] = trace_error
        if redis_error:
            response["rate_limiter_redis_error"] = redis_error
        return response

    # ------------------------------------------------------------------
    # Refactor 4: explicit backend factory
    # ------------------------------------------------------------------

    def _build_retrieval_backend(self, s: Settings):
        """
        Returns (RetrieverPort, DocumentIndexerPort).

        Both are the same adapter instance for all current backends.
        This is a documented temporary decision: retriever and indexer
        are separated at the port level (Refactor 1) so they CAN be
        backed by different adapters if operational needs require it.
        """
        if s.retrieval_backend == "qdrant":
            return self._build_qdrant_backend(s)
        return self._build_memory_backend(s)

    def _build_memory_backend(self, s: Settings):
        try:
            from infrastructure.retrieval.haystack_retriever_adapter import HaystackRetrieverAdapter

            # Haystack's in-memory dense path currently supports OpenAI embedders.
            # Other embedding providers fall back to the adapter's BM25 mode.
            api_key = s.get_openai_key() if s.embedding_provider == "openai" and s.openai_api_key is not None else None
            adapter = HaystackRetrieverAdapter(
                openai_api_key=api_key,
                openai_embedding_model=s.openai_embedding_model,
                top_k=s.retrieval_top_k,
            )
            return adapter, adapter   # satisfies both RetrieverPort and DocumentIndexerPort
        except (ModuleNotFoundError, ImportError) as exc:
            logger.warning("Memory retrieval backend unavailable; using missing-dependency placeholder: %s", exc)
            adapter = _MissingDependencyRetrieverIndexer("memory", getattr(exc, "name", None) or "haystack/openai")
            return adapter, adapter

    def _build_qdrant_backend(self, s: Settings):
        if not s.qdrant_url:
            raise ValueError(
                "QDRANT_URL must be set when RETRIEVAL_BACKEND=qdrant. "
                "Set it in .env or switch RETRIEVAL_BACKEND=memory for local dev."
            )
        try:
            from qdrant_client import AsyncQdrantClient
            from infrastructure.vectorstore.qdrant_adapter import QdrantRetrieverAdapter

            embedder, vector_size = self._build_embedder(s)
            qdrant_key = s.qdrant_api_key.get_secret_value() if s.qdrant_api_key else None
            client = AsyncQdrantClient(url=s.qdrant_url, api_key=qdrant_key, check_compatibility=False)
            adapter = QdrantRetrieverAdapter(
                client=client,
                embedder=embedder,
                collection=s.qdrant_collection,
                vector_size=vector_size,
                chunk_size=512,
                chunk_overlap=64,
            )
            return adapter, adapter
        except (ModuleNotFoundError, ImportError) as exc:
            logger.warning("Qdrant retrieval backend unavailable; using missing-dependency placeholder: %s", exc)
            adapter = _MissingDependencyRetrieverIndexer("qdrant", getattr(exc, "name", None) or "qdrant/openai")
            return adapter, adapter

    def _build_embedder(self, s: Settings):
        if s.embedding_provider == "openai":
            from infrastructure.llm.openai_embedder_adapter import OpenAIEmbedderAdapter
            from openai import AsyncOpenAI

            return (
                OpenAIEmbedderAdapter(
                    client=AsyncOpenAI(api_key=s.get_openai_key()),
                    model=s.openai_embedding_model,
                ),
                s.embedding_vector_size,
            )

        if s.embedding_provider == "gemini":
            from google import genai
            from infrastructure.llm.gemini_embedder_adapter import GeminiEmbedderAdapter

            return (
                GeminiEmbedderAdapter(
                    client=genai.Client(api_key=s.get_gemini_key()),
                    model=s.gemini_embedding_model,
                    output_dimensionality=s.embedding_vector_size,
                ),
                s.embedding_vector_size,
            )

        raise ValueError(f"Unknown embedding provider: {s.embedding_provider}")

    # ------------------------------------------------------------------
    # Other builders (unchanged from original)
    # ------------------------------------------------------------------

    def _build_llm(self, s: Settings, system_prompt: str):
        if s.llm_provider == "openai":
            try:
                from openai import AsyncOpenAI
                from infrastructure.llm.openai_adapter import OpenAIAdapter
                client = AsyncOpenAI(api_key=s.get_openai_key())
                return OpenAIAdapter(
                    client=client,
                    model_name=s.openai_model,
                    temperature=s.llm_temperature,
                    max_tokens=s.llm_max_tokens,
                    timeout_seconds=s.llm_timeout_seconds,
                    retry_max_attempts=s.llm_retry_max_attempts,
                    retry_backoff_min_seconds=s.llm_retry_backoff_min_seconds,
                    retry_backoff_max_seconds=s.llm_retry_backoff_max_seconds,
                    system_prompt=system_prompt,
                )
            except (ModuleNotFoundError, ImportError) as exc:
                logger.warning("OpenAI provider unavailable; using missing-dependency LLM placeholder: %s", exc)
                return _MissingDependencyLLM("openai", getattr(exc, "name", None) or "openai")
        elif s.llm_provider == "anthropic":
            try:
                from anthropic import AsyncAnthropic
                from infrastructure.llm.anthropic_adapter import AnthropicAdapter
                client = AsyncAnthropic(api_key=s.get_anthropic_key())
                return AnthropicAdapter(
                    client=client,
                    model_name=s.anthropic_model,
                    temperature=s.llm_temperature,
                    max_tokens=s.llm_max_tokens,
                    timeout_seconds=s.llm_timeout_seconds,
                    retry_max_attempts=s.llm_retry_max_attempts,
                    retry_backoff_min_seconds=s.llm_retry_backoff_min_seconds,
                    retry_backoff_max_seconds=s.llm_retry_backoff_max_seconds,
                    system_prompt=system_prompt,
                )
            except (ModuleNotFoundError, ImportError) as exc:
                logger.warning("Anthropic provider unavailable; using missing-dependency LLM placeholder: %s", exc)
                return _MissingDependencyLLM("anthropic", getattr(exc, "name", None) or "anthropic")
        elif s.llm_provider == "gemini":
            try:
                from google import genai
                from infrastructure.llm.gemini_adapter import GeminiAdapter
                client = genai.Client(api_key=s.get_gemini_key())
                return GeminiAdapter(
                    client=client,
                    model_name=s.gemini_model,
                    temperature=s.llm_temperature,
                    max_tokens=s.llm_max_tokens,
                    timeout_seconds=s.llm_timeout_seconds,
                    retry_max_attempts=s.llm_retry_max_attempts,
                    retry_backoff_min_seconds=s.llm_retry_backoff_min_seconds,
                    retry_backoff_max_seconds=s.llm_retry_backoff_max_seconds,
                    system_prompt=system_prompt,
                )
            except (ModuleNotFoundError, ImportError) as exc:
                logger.warning("Gemini provider unavailable; using missing-dependency LLM placeholder: %s", exc)
                return _MissingDependencyLLM("gemini", getattr(exc, "name", None) or "google-genai")
        raise ValueError(f"Unknown LLM provider: {s.llm_provider}")

    def _build_document_store(self):
        from infrastructure.persistence.in_memory_document_store import InMemoryDocumentStore
        return InMemoryDocumentStore()

    def _build_eval_infrastructure(self, s: Settings):
        from infrastructure.evaluation.json_dataset_store import JsonFileDatasetStore
        from infrastructure.evaluation.in_memory_eval_store import InMemoryEvalStore

        dataset_store = JsonFileDatasetStore(datasets_dir=s.eval_datasets_dir)
        eval_store = InMemoryEvalStore()

        # Try OpenAI scorers first, then fall back to Gemini scorers.
        try:
            from infrastructure.evaluation.llm_scorers import (
                LLMFaithfulnessScorer,
                LLMAnswerRelevanceScorer,
                HeuristicContextRecallScorer,
            )
            from evaluation.orchestrator import EvalOrchestrator
            from openai import AsyncOpenAI

            judge_client = AsyncOpenAI(api_key=s.get_openai_key())
            scorers = [
                LLMFaithfulnessScorer(client=judge_client, judge_model=s.eval_judge_model),
                LLMAnswerRelevanceScorer(client=judge_client, judge_model=s.eval_judge_model),
                HeuristicContextRecallScorer(),
            ]
            orchestrator = EvalOrchestrator(
                scorers=scorers,
                eval_store=eval_store,
                quality_thresholds=s.eval_quality_thresholds,
            )
            return dataset_store, eval_store, orchestrator
        except (ModuleNotFoundError, ImportError, ValueError):
            pass  # fall through to Gemini

        try:
            from infrastructure.evaluation.gemini_llm_scorers import (
                GeminiFaithfulnessScorer,
                GeminiAnswerRelevanceScorer,
            )
            from infrastructure.evaluation.llm_scorers import HeuristicContextRecallScorer
            from evaluation.orchestrator import EvalOrchestrator
            from google import genai

            judge_model = s.gemini_model
            judge_client = genai.Client(api_key=s.get_gemini_key())
            scorers = [
                GeminiFaithfulnessScorer(client=judge_client, judge_model=judge_model),
                GeminiAnswerRelevanceScorer(client=judge_client, judge_model=judge_model),
                HeuristicContextRecallScorer(),
            ]
            orchestrator = EvalOrchestrator(
                scorers=scorers,
                eval_store=eval_store,
                quality_thresholds=s.eval_quality_thresholds,
            )
            logger.info("Evaluation judge: using Gemini (%s)", judge_model)
            return dataset_store, eval_store, orchestrator
        except (ModuleNotFoundError, ImportError, ValueError) as exc:
            logger.warning("Evaluation judge dependencies unavailable; using no-op evaluation infrastructure: %s", exc)
            return dataset_store, _NoOpEvalStore(), _NoOpEvalOrchestrator()

    def _register_event_handlers(self) -> None:
        from domain.events import QuestionAnswered
        from evaluation.batch_eval import OnlineEvalEventHandler

        if not self.profile_policy.is_enabled("online_eval"):
            logger.debug(
                "OnlineEvalEventHandler disabled by profile | profile=%s",
                self.profile.name,
            )
            return

        # Refactor 2: handler receives trace_store to load full answer.
        handler = OnlineEvalEventHandler(
            orchestrator=self.eval_orchestrator,
            trace_store=self.trace_store,
        )
        self.event_bus.subscribe(QuestionAnswered, handler.handle)
        logger.debug("Registered OnlineEvalEventHandler for QuestionAnswered.")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


_container: Container | None = None


def get_container() -> Container:
    global _container
    if _container is None:
        raise RuntimeError("Container not initialized. Call init_container() at startup.")
    return _container


def init_container(settings: Settings | None = None) -> Container:
    global _container
    _container = Container(settings=settings or get_settings())
    return _container
