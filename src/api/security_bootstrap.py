from __future__ import annotations

from typing import Any

from api.middleware import (
    ALL_SCOPES,
    InMemoryRateLimiter,
    SCOPE_EVALUATION,
    SCOPE_INGESTION,
    SCOPE_QA,
)


def build_security_components(settings: Any, logger: Any) -> tuple[dict[str, set[str]], dict[str, str], Any]:
    key_scopes: dict[str, set[str]] = {}
    key_roles: dict[str, str] = {}
    rate_limiter = None

    if not settings.api_key_auth_enabled:
        return key_scopes, key_roles, rate_limiter

    def _add_key(raw_key: str | None, scopes: set[str], role: str | None = None) -> None:
        if raw_key is None:
            return
        cleaned = raw_key.strip()
        if not cleaned:
            return
        key_scopes.setdefault(cleaned, set()).update(scopes)
        if role is not None:
            key_roles[cleaned] = role

    # Backward-compatible admin key with full access.
    _add_key(settings.get_api_key(), set(ALL_SCOPES))

    # Optional role-centric keys.
    _add_key(
        settings.api_support_key.get_secret_value() if settings.api_support_key else None,
        {SCOPE_QA},
        role="support",
    )
    _add_key(
        settings.api_ops_key.get_secret_value() if settings.api_ops_key else None,
        {SCOPE_QA, SCOPE_INGESTION, SCOPE_EVALUATION},
        role="ops",
    )
    _add_key(
        settings.api_admin_key.get_secret_value() if settings.api_admin_key else None,
        set(ALL_SCOPES),
        role="admin",
    )

    # Optional scoped keys.
    _add_key(
        settings.api_qa_key.get_secret_value() if settings.api_qa_key else None,
        {SCOPE_QA},
    )
    _add_key(
        settings.api_ingestion_key.get_secret_value() if settings.api_ingestion_key else None,
        {SCOPE_INGESTION},
    )
    _add_key(
        settings.api_evaluation_key.get_secret_value() if settings.api_evaluation_key else None,
        {SCOPE_EVALUATION},
    )

    _scope_limits = {
        SCOPE_QA: settings.qa_rate_limit_per_minute,
        SCOPE_INGESTION: settings.ingestion_rate_limit_per_minute,
        SCOPE_EVALUATION: settings.evaluation_rate_limit_per_minute,
    }

    if settings.rate_limiter_backend == "redis":
        from api.middleware.rate_limiter_redis import RedisRateLimiter

        rate_limiter = RedisRateLimiter(
            redis_url=settings.redis_url,
            window_seconds=settings.rate_limit_window_seconds,
            scope_limits=_scope_limits,
        )
        logger.info("Rate limiter: Redis", redis_url=settings.redis_url)
    else:
        rate_limiter = InMemoryRateLimiter(
            window_seconds=settings.rate_limit_window_seconds,
            scope_limits=_scope_limits,
        )
        logger.info("Rate limiter: in-memory (single-instance)")

    return key_scopes, key_roles, rate_limiter