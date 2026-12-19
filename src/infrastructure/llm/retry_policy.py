from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from tenacity import (
    AsyncRetrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

T = TypeVar("T")


_TRANSIENT_STATUS_CODES = {408, 409, 425, 429}


def is_retryable_llm_exception(provider: str, exc: Exception) -> bool:
    """Returns True when an LLM exception should be retried."""
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError, ConnectionError)):
        return True

    status_code = getattr(exc, "status_code", None)
    if isinstance(status_code, int):
        if status_code in _TRANSIENT_STATUS_CODES:
            return True
        if status_code >= 500:
            return True
        return False

    name = type(exc).__name__.lower()
    provider_key = provider.lower()

    if "rate" in name and "limit" in name:
        return True
    if "timeout" in name or "connection" in name:
        return True

    if provider_key == "openai":
        return name in {"apitimeouterror", "apiconnectionerror", "internalservererror"}

    if provider_key == "anthropic":
        return name in {"ratelimiterror", "apiconnectionerror", "apitimeouterror"}

    if provider_key == "gemini":
        # Gemini raises client/server variants depending on transport and SDK version.
        if "server" in name:
            return True

    return False


async def run_with_retry(
    *,
    provider: str,
    operation: Callable[[], Awaitable[T]],
    timeout_seconds: float,
    max_attempts: int,
    backoff_min_seconds: float,
    backoff_max_seconds: float,
) -> T:
    """Execute an async LLM call with timeout and provider-aware retry logic."""
    async for attempt in AsyncRetrying(
        retry=retry_if_exception(
            lambda exc: is_retryable_llm_exception(provider, exc)
        ),
        wait=wait_exponential(
            multiplier=1,
            min=max(0.0, backoff_min_seconds),
            max=max(backoff_min_seconds, backoff_max_seconds),
        ),
        stop=stop_after_attempt(max(1, max_attempts)),
        reraise=True,
    ):
        with attempt:
            return await asyncio.wait_for(operation(), timeout=max(0.01, timeout_seconds))

    raise RuntimeError("Retry loop ended unexpectedly")
