"""
Application settings — loaded from environment variables or .env file.

Changes from original:
- retrieval_backend: "memory" | "qdrant" — explicit backend selection (Refactor 4).
- retrieval_min_sufficient_chunks: int — moved from domain constants (Refactor 5).
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_env: Literal["development", "staging", "production"] = "development"
    log_level: str = "INFO"
    service_name: str = "rag-system"
    assistant_profile: str = "knowledge_assistant"
    cors_allowed_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:3001",
            "http://127.0.0.1:3001",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
            "http://localhost:8010",
            "http://127.0.0.1:8010",
        ]
    )
    expose_api_docs: bool = False

    # API security
    api_key_auth_enabled: bool = True
    api_key: Optional[SecretStr] = None
    api_support_key: Optional[SecretStr] = None
    api_ops_key: Optional[SecretStr] = None
    api_admin_key: Optional[SecretStr] = None
    api_qa_key: Optional[SecretStr] = None
    api_ingestion_key: Optional[SecretStr] = None
    api_evaluation_key: Optional[SecretStr] = None
    api_tenant_enforcement_enabled: bool = False
    api_tenant_id: Optional[str] = None
    api_tenant_header_name: str = "x-tenant-id"
    api_resource_enforcement_enabled: bool = False
    api_project_header_name: str = "x-project-id"
    api_allowed_project_ids: list[str] = Field(default_factory=list)
    api_allowed_eval_dataset_ids: list[str] = Field(default_factory=list)
    rate_limit_window_seconds: int = 60
    qa_rate_limit_per_minute: int = 60
    ingestion_rate_limit_per_minute: int = 10
    evaluation_rate_limit_per_minute: int = 10
    # "memory" = single-instance in-process limiter (default)
    # "redis"  = shared limiter for multi-instance deployments (requires REDIS_URL)
    rate_limiter_backend: Literal["memory", "redis"] = "memory"

    # LLM
    llm_provider: Literal["openai", "anthropic", "gemini"] = "openai"
    openai_api_key: Optional[SecretStr] = None
    openai_model: str = "gpt-4o"
    anthropic_api_key: Optional[SecretStr] = None
    anthropic_model: str = "claude-3-5-sonnet-20241022"
    gemini_api_key: Optional[SecretStr] = None
    gemini_model: str = "gemini-2.5-flash"
    llm_temperature: float = 0.0
    llm_max_tokens: int = 1024
    llm_timeout_seconds: float = 30.0
    llm_retry_max_attempts: int = 4
    llm_retry_backoff_min_seconds: float = 1.0
    llm_retry_backoff_max_seconds: float = 30.0

    # Embeddings
    embedding_provider: Literal["openai", "gemini"] = "openai"
    openai_embedding_model: str = "text-embedding-3-small"
    gemini_embedding_model: str = "gemini-embedding-001"
    embedding_vector_size: int = 1536

    # Retrieval — backend selection (Refactor 4)
    retrieval_backend: Literal["memory", "qdrant"] = "memory"
    retrieval_top_k: int = 5

    # Retrieval policy — configurable thresholds (Refactor 5)
    retrieval_min_relevance_score: float = 0.60
    retrieval_min_sufficient_chunks: int = 1

    # Qdrant (used when retrieval_backend = "qdrant")
    qdrant_url: Optional[str] = None
    qdrant_api_key: Optional[SecretStr] = None
    qdrant_collection: str = "rag_documents"

    # Trace persistence
    trace_store_backend: Literal["memory", "postgres"] = "memory"
    postgres_dsn: Optional[SecretStr] = None
    trace_store_auto_create_schema: bool = True

    # Evaluation
    eval_judge_model: str = "gpt-4o"
    eval_datasets_dir: Path = Path("tests/eval/datasets")
    eval_quality_thresholds: dict[str, float] = Field(
        default={"faithfulness": 0.70, "answer_relevance": 0.65}
    )
    eval_max_concurrency: int = 4

    # Observability
    otlp_endpoint: Optional[str] = None
    otel_console_exporter: bool = False
    metrics_window_size: int = 200
    llm_prompt_token_cost_per_1k: float = 0.005
    llm_completion_token_cost_per_1k: float = 0.015

    # Workers
    redis_url: str = "redis://localhost:6379"

    def get_openai_key(self) -> str:
        if self.openai_api_key is None:
            raise ValueError("OPENAI_API_KEY is not set.")
        return self.openai_api_key.get_secret_value()

    def get_anthropic_key(self) -> str:
        if self.anthropic_api_key is None:
            raise ValueError("ANTHROPIC_API_KEY is not set.")
        return self.anthropic_api_key.get_secret_value()

    def get_gemini_key(self) -> str:
        if self.gemini_api_key is None:
            raise ValueError("GEMINI_API_KEY is not set.")
        return self.gemini_api_key.get_secret_value()

    def get_api_key(self) -> str:
        if self.api_key is None:
            raise ValueError("API_KEY must be set when API_KEY_AUTH_ENABLED=true.")
        value = self.api_key.get_secret_value()
        if not value.strip():
            raise ValueError("API_KEY must not be blank when API_KEY_AUTH_ENABLED=true.")
        return value

    def get_postgres_dsn(self) -> str:
        if self.postgres_dsn is None:
            raise ValueError("POSTGRES_DSN must be set when TRACE_STORE_BACKEND=postgres.")
        value = self.postgres_dsn.get_secret_value()
        if not value.strip():
            raise ValueError("POSTGRES_DSN must not be blank when TRACE_STORE_BACKEND=postgres.")
        return value

    @model_validator(mode="after")
    def _validate_production_hardening(self) -> "Settings":
        """Reject unsafe defaults when APP_ENV=production."""
        if self.app_env == "production":
            # CORS: localhost origins must not appear in production.
            _dev_patterns = ("localhost", "127.0.0.1", "0.0.0.0")
            bad_origins = [
                o for o in self.cors_allowed_origins
                if any(p in o for p in _dev_patterns)
            ]
            if bad_origins:
                raise ValueError(
                    f"CORS_ALLOWED_ORIGINS contains development origins in production: "
                    f"{bad_origins}. Set CORS_ALLOWED_ORIGINS explicitly for production."
                )
            # API key must be explicitly provided in production.
            if not self.api_key_auth_enabled:
                raise ValueError(
                    "API_KEY_AUTH_ENABLED must be true in production."
                )
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def api_docs_enabled(self) -> bool:
        return not self.is_production or self.expose_api_docs
