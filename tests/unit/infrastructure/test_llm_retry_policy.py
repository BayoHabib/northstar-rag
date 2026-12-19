from __future__ import annotations

import asyncio

import pytest

from infrastructure.llm.retry_policy import is_retryable_llm_exception, run_with_retry


class _StatusCodeError(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__(f"status={status_code}")
        self.status_code = status_code


class _RateLimitError(Exception):
    pass


class _AuthError(Exception):
    pass


def test_is_retryable_llm_exception_handles_status_codes_and_names():
    assert is_retryable_llm_exception("openai", _StatusCodeError(429)) is True
    assert is_retryable_llm_exception("openai", _StatusCodeError(503)) is True
    assert is_retryable_llm_exception("openai", _StatusCodeError(400)) is False
    assert is_retryable_llm_exception("gemini", _RateLimitError("limited")) is True
    assert is_retryable_llm_exception("openai", _AuthError("bad creds")) is False


@pytest.mark.asyncio
async def test_run_with_retry_retries_retryable_exception_until_success():
    attempts = {"count": 0}

    async def flaky_call() -> str:
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise _StatusCodeError(503)
        return "ok"

    result = await run_with_retry(
        provider="openai",
        operation=flaky_call,
        timeout_seconds=1.0,
        max_attempts=3,
        backoff_min_seconds=0.0,
        backoff_max_seconds=0.0,
    )

    assert result == "ok"
    assert attempts["count"] == 3


@pytest.mark.asyncio
async def test_run_with_retry_does_not_retry_non_retryable_exception():
    attempts = {"count": 0}

    async def bad_request_call() -> str:
        attempts["count"] += 1
        raise _StatusCodeError(400)

    with pytest.raises(_StatusCodeError):
        await run_with_retry(
            provider="openai",
            operation=bad_request_call,
            timeout_seconds=1.0,
            max_attempts=4,
            backoff_min_seconds=0.0,
            backoff_max_seconds=0.0,
        )

    assert attempts["count"] == 1


@pytest.mark.asyncio
async def test_run_with_retry_retries_timeout_error():
    attempts = {"count": 0}

    async def timeout_then_success() -> str:
        attempts["count"] += 1
        if attempts["count"] < 2:
            await asyncio.sleep(0.05)
        return "ok"

    result = await run_with_retry(
        provider="gemini",
        operation=timeout_then_success,
        timeout_seconds=0.01,
        max_attempts=2,
        backoff_min_seconds=0.0,
        backoff_max_seconds=0.0,
    )

    assert result == "ok"
    assert attempts["count"] == 2
