"""Unit tests for RedisRateLimiter.

Uses fakeredis.aioredis when available; falls back to a minimal async mock so
the test suite always passes even without the redis[asyncio] extra.
"""
from __future__ import annotations

import logging
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from api.middleware.rate_limiter import SCOPE_QA


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_limiter_with_mock_redis(scope_limit: int = 5, window: int = 60):
    """Create a RedisRateLimiter with `_redis` replaced by a MagicMock.

    Returns (limiter, mock_redis, mock_script) so tests can control return values.
    """
    from api.middleware.rate_limiter_redis import RedisRateLimiter

    mock_script = AsyncMock(return_value=1)
    mock_redis = MagicMock()
    mock_redis.register_script = MagicMock(return_value=mock_script)
    mock_redis.aclose = AsyncMock()

    with patch("redis.asyncio.from_url", return_value=mock_redis):
        limiter = RedisRateLimiter(
            redis_url="redis://localhost:6379",
            window_seconds=window,
            scope_limits={SCOPE_QA: scope_limit},
        )

    return limiter, mock_redis, mock_script


# ---------------------------------------------------------------------------
# Tests using fakeredis when available
# ---------------------------------------------------------------------------

@pytest.fixture
def fake_redis_client():
    """Return a fakeredis async client, or skip the test if unavailable."""
    try:
        import fakeredis.aioredis as fakeredis  # type: ignore
        return fakeredis.FakeRedis()
    except ImportError:
        pytest.skip("fakeredis[aioredis] not installed — skipping Redis live tests")


@pytest.mark.asyncio
async def test_allow_within_limit_fakeredis(fake_redis_client):
    from api.middleware.rate_limiter_redis import RedisRateLimiter

    with patch("redis.asyncio.from_url", return_value=fake_redis_client):
        limiter = RedisRateLimiter(
            redis_url="redis://localhost:6379",
            window_seconds=60,
            scope_limits={SCOPE_QA: 3},
        )

    for _ in range(3):
        assert await limiter.allow("key1", SCOPE_QA) is True


@pytest.mark.asyncio
async def test_deny_when_limit_exceeded_fakeredis(fake_redis_client):
    from api.middleware.rate_limiter_redis import RedisRateLimiter

    with patch("redis.asyncio.from_url", return_value=fake_redis_client):
        limiter = RedisRateLimiter(
            redis_url="redis://localhost:6379",
            window_seconds=60,
            scope_limits={SCOPE_QA: 2},
        )

    assert await limiter.allow("key1", SCOPE_QA) is True
    assert await limiter.allow("key1", SCOPE_QA) is True
    assert await limiter.allow("key1", SCOPE_QA) is False


@pytest.mark.asyncio
async def test_different_keys_are_independent_fakeredis(fake_redis_client):
    from api.middleware.rate_limiter_redis import RedisRateLimiter

    with patch("redis.asyncio.from_url", return_value=fake_redis_client):
        limiter = RedisRateLimiter(
            redis_url="redis://localhost:6379",
            window_seconds=60,
            scope_limits={SCOPE_QA: 1},
        )

    assert await limiter.allow("keyA", SCOPE_QA) is True
    assert await limiter.allow("keyB", SCOPE_QA) is True   # independent bucket
    assert await limiter.allow("keyA", SCOPE_QA) is False  # keyA exhausted


# ---------------------------------------------------------------------------
# Tests using pure mocks (always run — no extra dependency needed)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_allow_returns_true_when_script_returns_1():
    """When the Lua script returns 1, allow() must return True."""
    limiter, _redis, mock_script = _make_limiter_with_mock_redis(scope_limit=10)
    mock_script.return_value = 1

    result = await limiter.allow("testkey", SCOPE_QA)
    assert result is True
    mock_script.assert_awaited_once()


@pytest.mark.asyncio
async def test_deny_when_lua_script_returns_0():
    """When the Lua script returns 0, allow() must return False."""
    limiter, _redis, mock_script = _make_limiter_with_mock_redis(scope_limit=10)
    mock_script.return_value = 0

    result = await limiter.allow("testkey", SCOPE_QA)
    assert result is False


@pytest.mark.asyncio
async def test_unknown_scope_always_allowed():
    """A scope with no configured limit defaults to allow (no Redis call)."""
    limiter, _redis, mock_script = _make_limiter_with_mock_redis(scope_limit=5)

    result = await limiter.allow("testkey", "unknown_scope")
    assert result is True
    mock_script.assert_not_awaited()  # no Redis call for unknown scope


@pytest.mark.asyncio
async def test_close_calls_redis_aclose():
    """close() must call the underlying redis client aclose()."""
    limiter, mock_redis, _script = _make_limiter_with_mock_redis()

    await limiter.close()
    mock_redis.aclose.assert_called_once()


@pytest.mark.asyncio
async def test_lua_script_registered_lazily():
    """register_script() is called at most once (lazy init)."""
    limiter, mock_redis, _script = _make_limiter_with_mock_redis(scope_limit=10)

    await limiter.allow("key1", SCOPE_QA)
    await limiter.allow("key2", SCOPE_QA)

    mock_redis.register_script.assert_called_once()


@pytest.mark.asyncio
async def test_script_called_with_correct_bucket_key():
    """allow() passes the correct bucket key to the Lua script."""
    limiter, _redis, mock_script = _make_limiter_with_mock_redis(scope_limit=10)
    mock_script.return_value = 1

    await limiter.allow("my-api-key", SCOPE_QA)

    call_kwargs = mock_script.call_args
    keys = call_kwargs.kwargs.get("keys") or call_kwargs.args[0]
    assert keys == [f"ratelimit:my-api-key:{SCOPE_QA}"]


@pytest.mark.asyncio
async def test_allow_fail_open_when_redis_unavailable(caplog):
    """Redis errors should fail-open to avoid blocking traffic."""
    from redis.exceptions import RedisError

    limiter, _redis, mock_script = _make_limiter_with_mock_redis(scope_limit=10)
    mock_script.side_effect = RedisError("redis unavailable")

    with caplog.at_level(logging.WARNING):
        result = await limiter.allow("testkey", SCOPE_QA)

    assert result is True
    assert "fail-open" in caplog.text

