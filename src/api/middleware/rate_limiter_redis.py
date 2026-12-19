"""
Redis-backed sliding-window rate limiter.

Drop-in replacement for InMemoryRateLimiter — same ``allow()`` interface.
Uses a Redis sorted set per (api_key, scope) bucket:
  - Members are request timestamps (epoch seconds, float)
  - ZREMRANGEBYSCORE purges expired entries
  - ZCARD counts current entries
  - ZADD records the new request

All operations are pipelined in a single round-trip using a Lua script,
making the check-and-increment atomic.

Requirements:
    pip install redis[asyncio]  (redis>=4.2.0)

Usage:
    Set RATE_LIMITER_BACKEND=redis and REDIS_URL=redis://... in your .env.
    main.py selects this class automatically.
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING

from api.middleware.rate_limiter import ALL_SCOPES, SCOPE_EVALUATION, SCOPE_INGESTION, SCOPE_QA

if TYPE_CHECKING:
    pass

try:
    from redis.exceptions import RedisError
except Exception:  # pragma: no cover
    class RedisError(Exception):
        pass


logger = logging.getLogger(__name__)

# Lua script: atomic sliding-window check-and-increment.
# KEYS[1]  = bucket key  (string)
# ARGV[1]  = now         (epoch float as string)
# ARGV[2]  = cutoff      (epoch float as string, = now - window)
# ARGV[3]  = limit       (integer as string)
# ARGV[4]  = ttl_seconds (integer as string, for key expiry)
#
# Returns 1 if the request is allowed, 0 if rate-limited.
_LUA_SCRIPT = """
local key    = KEYS[1]
local now    = tonumber(ARGV[1])
local cutoff = tonumber(ARGV[2])
local limit  = tonumber(ARGV[3])
local ttl    = tonumber(ARGV[4])

redis.call('ZREMRANGEBYSCORE', key, '-inf', cutoff)
local count = redis.call('ZCARD', key)

if count >= limit then
    return 0
end

redis.call('ZADD', key, now, now .. ':' .. math.random(1, 1000000))
redis.call('EXPIRE', key, ttl)
return 1
"""


class RedisRateLimiter:
    """Per-key, per-scope sliding-window rate limiter backed by Redis.

    Suitable for multi-instance / horizontally-scaled deployments.
    All state is shared across instances via Redis.

    Parameters
    ----------
    redis_url:
        Redis connection URL, e.g. ``redis://localhost:6379``.
    window_seconds:
        Length of the sliding window in seconds.
    scope_limits:
        Mapping of scope name → max requests per window.
    """

    def __init__(
        self,
        redis_url: str,
        window_seconds: int,
        scope_limits: dict[str, int],
    ) -> None:
        try:
            import redis.asyncio as aioredis
        except ImportError as exc:  # pragma: no cover
            raise ImportError(
                "redis[asyncio] is required for RedisRateLimiter. "
                "Install it with: pip install 'redis[asyncio]'"
            ) from exc

        self._window_seconds = max(1, int(window_seconds))
        self._scope_limits = {scope: max(1, int(limit)) for scope, limit in scope_limits.items()}
        self._redis = aioredis.from_url(redis_url, decode_responses=False)
        self._script: object | None = None  # registered Lua script handle

    async def _get_script(self):
        """Register the Lua script once and cache the handle."""
        if self._script is None:
            self._script = self._redis.register_script(_LUA_SCRIPT)
        return self._script

    async def allow(self, api_key: str, scope: str) -> bool:
        """Return True if the request is within the rate limit, False otherwise."""
        limit = self._scope_limits.get(scope)
        if limit is None:
            return True

        now = time.time()
        cutoff = now - self._window_seconds
        bucket_key = f"ratelimit:{api_key}:{scope}"
        ttl = self._window_seconds + 1  # key auto-expires shortly after window

        script = await self._get_script()
        try:
            result = await script(
                keys=[bucket_key],
                args=[str(now), str(cutoff), str(limit), str(ttl)],
            )
            return bool(result)
        except RedisError as exc:
            # Fail-open: if Redis is temporarily unavailable, do not block traffic.
            logger.warning(
                "Redis rate limiter unavailable; allowing request (fail-open)",
                extra={"scope": scope, "error": str(exc)},
            )
            return True

    async def close(self) -> None:
        """Close the Redis connection pool gracefully."""
        await self._redis.aclose()


__all__ = ["RedisRateLimiter"]
