"""
OpenAI LLM Adapter — implements LLMPort.

Changes from original:
- model_identifier property added (required by LLMPort protocol, used by streaming path).
- system_prompt is injected by the container from the active assistant profile.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Any

from domain.entities import GeneratedAnswer, Query, RetrievedContext
from domain.exceptions import GenerationError
from domain.value_objects import ModelIdentifier, TokenCount
from infrastructure.llm.retry_policy import run_with_retry

logger = logging.getLogger(__name__)

try:
    import openai
    from openai import AsyncOpenAI
except ImportError as e:
    raise ImportError("openai package required for OpenAIAdapter") from e


_SYSTEM_PROMPT = """You are a precise and helpful assistant.
Answer the user's question based ONLY on the provided context.
If the context does not contain enough information to answer, say so clearly.
Do not hallucinate facts not present in the context."""


def _build_user_message(query: Query, context: RetrievedContext) -> str:
    return f"Context:\n{context.as_text()}\n\nQuestion: {query.text}"


class OpenAIAdapter:
    def __init__(
        self,
        client: AsyncOpenAI,
        model_name: str = "gpt-4o",
        temperature: float = 0.0,
        max_tokens: int = 1024,
        timeout_seconds: float = 30.0,
        retry_max_attempts: int = 4,
        retry_backoff_min_seconds: float = 1.0,
        retry_backoff_max_seconds: float = 30.0,
        system_prompt: str = _SYSTEM_PROMPT,
    ) -> None:
        self._client = client
        self._model = ModelIdentifier(provider="openai", name=model_name)
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._timeout_seconds = timeout_seconds
        self._retry_max_attempts = retry_max_attempts
        self._retry_backoff_min_seconds = retry_backoff_min_seconds
        self._retry_backoff_max_seconds = retry_backoff_max_seconds
        self._system_prompt = system_prompt

    @property
    def model_identifier(self) -> ModelIdentifier:
        return self._model

    async def generate(
        self,
        query: Query,
        context: RetrievedContext,
        trace_id: str,
    ) -> GeneratedAnswer:
        async def _op():
            return await self._client.chat.completions.create(
                model=self._model.name,
                temperature=self._temperature,
                max_tokens=self._max_tokens,
                messages=[
                    {"role": "system", "content": self._system_prompt},
                    {"role": "user", "content": _build_user_message(query, context)},
                ],
                metadata={"trace_id": trace_id, "query_id": query.id},
            )

        try:
            response = await run_with_retry(
                provider="openai",
                operation=_op,
                timeout_seconds=self._timeout_seconds,
                max_attempts=self._retry_max_attempts,
                backoff_min_seconds=self._retry_backoff_min_seconds,
                backoff_max_seconds=self._retry_backoff_max_seconds,
            )
        except openai.AuthenticationError as e:
            raise GenerationError(f"OpenAI authentication failed: {e}") from e
        except openai.BadRequestError as e:
            raise GenerationError(f"OpenAI bad request: {e}") from e
        except Exception as e:
            raise GenerationError(f"OpenAI generation failed: {e}") from e

        choice = response.choices[0]
        usage = response.usage

        return GeneratedAnswer(
            text=choice.message.content or "",
            query=query,
            context=context,
            model=self._model,
            trace_id=trace_id,
            prompt_tokens=TokenCount(usage.prompt_tokens) if usage else None,
            completion_tokens=TokenCount(usage.completion_tokens) if usage else None,
        )

    async def stream(
        self,
        query: Query,
        context: RetrievedContext,
        trace_id: str,
    ) -> AsyncIterator[str]:
        async def _op():
            return await self._client.chat.completions.create(
                model=self._model.name,
                temperature=self._temperature,
                max_tokens=self._max_tokens,
                stream=True,
                messages=[
                    {"role": "system", "content": self._system_prompt},
                    {"role": "user", "content": _build_user_message(query, context)},
                ],
            )

        try:
            stream = await run_with_retry(
                provider="openai",
                operation=_op,
                timeout_seconds=self._timeout_seconds,
                max_attempts=self._retry_max_attempts,
                backoff_min_seconds=self._retry_backoff_min_seconds,
                backoff_max_seconds=self._retry_backoff_max_seconds,
            )
        except Exception as e:
            raise GenerationError(f"OpenAI stream failed: {e}") from e

        return self._yield_chunks(stream)

    @staticmethod
    async def _yield_chunks(stream: Any) -> AsyncIterator[str]:
        async for chunk in stream:
            delta = chunk.choices[0].delta
            if delta and delta.content:
                yield delta.content
