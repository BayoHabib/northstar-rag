"""
API middleware package.

Public API — import from here to avoid coupling to internal module layout.
"""

from api.middleware.auth import build_auth_middleware, is_auth_exempt, scope_for_path
from api.middleware.kpi_tracker import KpiTracker, build_kpi_middleware
from api.middleware.rate_limiter import (
    ALL_SCOPES,
    SCOPE_EVALUATION,
    SCOPE_INGESTION,
    SCOPE_QA,
    InMemoryRateLimiter,
)

__all__ = [
    # auth
    "build_auth_middleware",
    "is_auth_exempt",
    "scope_for_path",
    # kpi
    "KpiTracker",
    "build_kpi_middleware",
    # rate limiter
    "InMemoryRateLimiter",
    "ALL_SCOPES",
    "SCOPE_QA",
    "SCOPE_INGESTION",
    "SCOPE_EVALUATION",
    # RedisRateLimiter is NOT imported here — it has an optional dep (redis[asyncio]).
    # Import it directly: from api.middleware.rate_limiter_redis import RedisRateLimiter
]
