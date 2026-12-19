"""
Anthropic LLM Adapter — implements LLMPort.

Changes from original:
- model_identifier property added (required by LLMPort protocol).
- system_prompt is injected by the container from the active assistant profile.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator

from domain.entities import GeneratedAnswer, Query, RetrievedContext
from domain.exceptions import GenerationError
from domain.value_objects import ModelIdentifier, TokenCount
from infrastructure.llm.retry_policy import run_with_retry

logger = logging.getLogger(__name__)

try:
    import anthropic
    from anthropic import AsyncAnthropic
except ImportError as e:
    raise ImportError("anthropic package required for AnthropicAdapter") from e


_SYSTEM_PROMPT = """You are a precise and helpful assistant.
Answer the user's question based ONLY on the provided context.
If the context does not contain enough information to answer, say so clearly.
Do not hallucinate facts not present in the context."""


class AnthropicAdapter:
    def __init__(
        self,
        client: AsyncAnthropic,
        model_name: str = "claude-3-5-sonnet-20241022",
        temperature: float = 0.0,
        max_tokens: int = 1024,
        timeout_seconds: float = 30.0,
        retry_max_attempts: int = 4,
        retry_backoff_min_seconds: float = 1.0,
        retry_backoff_max_seconds: float = 30.0,
        system_prompt: str = _SYSTEM_PROMPT,
    ) -> None:
        self._client = client
        self._model = ModelIdentifier(provider="anthropic", name=model_name)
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
        user_content = f"Context:\n{context.as_text()}\n\nQuestion: {query.text}"

        async def _op():
            return await self._client.messages.create(
                model=self._model.name,
                max_tokens=self._max_tokens,
                system=self._system_prompt,
                messages=[{"role": "user", "content": user_content}],
            )

        try:
            response = await run_with_retry(
                provider="anthropic",
                operation=_op,
                timeout_seconds=self._timeout_seconds,
                max_attempts=self._retry_max_attempts,
                backoff_min_seconds=self._retry_backoff_min_seconds,
                backoff_max_seconds=self._retry_backoff_max_seconds,
            )
        except anthropic.AuthenticationError as e:
            raise GenerationError(f"Anthropic auth failed: {e}") from e
        except Exception as e:
            raise GenerationError(f"Anthropic generation failed: {e}") from e

        text = "".join(
            block.text for block in response.content if hasattr(block, "text")
        )

        return GeneratedAnswer(
            text=text,
            query=query,
            context=context,
            model=self._model,
            trace_id=trace_id,
            prompt_tokens=TokenCount(response.usage.input_tokens),
            completion_tokens=TokenCount(response.usage.output_tokens),
        )

    async def stream(
        self,
        query: Query,
        context: RetrievedContext,
        trace_id: str,
    ) -> AsyncIterator[str]:
        user_content = f"Context:\n{context.as_text()}\n\nQuestion: {query.text}"

        async def _op():
            return self._client.messages.stream(
                model=self._model.name,
                max_tokens=self._max_tokens,
                system=self._system_prompt,
                messages=[{"role": "user", "content": user_content}],
            )

        try:
            stream_ctx = await run_with_retry(
                provider="anthropic",
                operation=_op,
                timeout_seconds=self._timeout_seconds,
                max_attempts=self._retry_max_attempts,
                backoff_min_seconds=self._retry_backoff_min_seconds,
                backoff_max_seconds=self._retry_backoff_max_seconds,
            )
        except Exception as e:
            raise GenerationError(f"Anthropic stream failed: {e}") from e

        return self._yield_chunks(stream_ctx)

    @staticmethod
    async def _yield_chunks(stream_ctx) -> AsyncIterator[str]:
        async with stream_ctx as stream:
            async for text in stream.text_stream:
                yield text
