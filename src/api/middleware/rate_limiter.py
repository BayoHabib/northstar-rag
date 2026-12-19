"""
In-memory sliding-window rate limiter.

Extracted from api.main so it can be swapped independently per client.
Replace this module with a Redis-backed limiter for multi-instance deployments.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque

# Scope constants — used by auth middleware and container wiring.
SCOPE_QA = "qa:read"
SCOPE_INGESTION = "ingestion:admin"
SCOPE_EVALUATION = "evaluation:admin"
ALL_SCOPES: frozenset[str] = frozenset({SCOPE_QA, SCOPE_INGESTION, SCOPE_EVALUATION})


class InMemoryRateLimiter:
    """Per-key, per-scope sliding-window rate limiter backed by in-process memory.

    Suitable for single-process / single-instance deployments.
    For horizontal scaling, replace with a shared backend (e.g. Redis INCR + EXPIRE).
    """

    def __init__(self, window_seconds: int, scope_limits: dict[str, int]) -> None:
        self._window_seconds = max(1, int(window_seconds))
        self._scope_limits = {scope: max(1, int(limit)) for scope, limit in scope_limits.items()}
        self._events: dict[tuple[str, str], deque[float]] = {}
        self._lock = asyncio.Lock()

    async def allow(self, api_key: str, scope: str) -> bool:
        """Return True if the request is within the rate limit, False otherwise."""
        limit = self._scope_limits.get(scope)
        if limit is None:
            return True

        now = time.monotonic()
        cutoff = now - self._window_seconds
        bucket_key = (api_key, scope)

        async with self._lock:
            bucket = self._events.setdefault(bucket_key, deque())
            while bucket and bucket[0] < cutoff:
                bucket.popleft()

            if len(bucket) >= limit:
                return False

            bucket.append(now)
            return True
