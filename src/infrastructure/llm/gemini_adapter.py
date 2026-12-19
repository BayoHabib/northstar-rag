"""
Gemini LLM Adapter -- implements LLMPort through the Google Gen AI SDK.

The adapter uses the same injected system prompt for non-streaming and
streaming generation, matching the OpenAI and Anthropic adapters.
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
    from google import genai
    from google.genai import types
except ImportError as e:
    raise ImportError("google-genai package required for GeminiAdapter") from e


_SYSTEM_PROMPT = """You are a precise and helpful assistant.
Answer the user's question based ONLY on the provided context.
If the context does not contain enough information to answer, say so clearly.
Do not hallucinate facts not present in the context."""


def _build_user_content(query: Query, context: RetrievedContext) -> str:
    return f"Context:\n{context.as_text()}\n\nQuestion: {query.text}"


def _token_count(usage: Any, field_name: str) -> TokenCount | None:
    value = getattr(usage, field_name, None) if usage is not None else None
    return TokenCount(int(value)) if value is not None else None


class GeminiAdapter:
    def __init__(
        self,
        client: genai.Client,
        model_name: str = "gemini-2.5-flash",
        temperature: float = 0.0,
        max_tokens: int = 1024,
        timeout_seconds: float = 30.0,
        retry_max_attempts: int = 4,
        retry_backoff_min_seconds: float = 1.0,
        retry_backoff_max_seconds: float = 30.0,
        system_prompt: str = _SYSTEM_PROMPT,
    ) -> None:
        self._client = client
        self._model = ModelIdentifier(provider="gemini", name=model_name)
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

    def _config(self) -> types.GenerateContentConfig:
        return types.GenerateContentConfig(
            temperature=self._temperature,
            max_output_tokens=self._max_tokens,
            system_instruction=self._system_prompt,
        )

    async def generate(
        self,
        query: Query,
        context: RetrievedContext,
        trace_id: str,
    ) -> GeneratedAnswer:
        async def _op():
            return await self._client.aio.models.generate_content(
                model=self._model.name,
                contents=_build_user_content(query, context),
                config=self._config(),
            )

        try:
            response = await run_with_retry(
                provider="gemini",
                operation=_op,
                timeout_seconds=self._timeout_seconds,
                max_attempts=self._retry_max_attempts,
                backoff_min_seconds=self._retry_backoff_min_seconds,
                backoff_max_seconds=self._retry_backoff_max_seconds,
            )
            text = response.text or ""
        except Exception as e:
            raise GenerationError(f"Gemini generation failed: {e}") from e

        usage = getattr(response, "usage_metadata", None)

        return GeneratedAnswer(
            text=text,
            query=query,
            context=context,
            model=self._model,
            trace_id=trace_id,
            prompt_tokens=_token_count(usage, "prompt_token_count"),
            completion_tokens=(
                _token_count(usage, "candidates_token_count")
                or _token_count(usage, "output_token_count")
            ),
        )

    async def stream(
        self,
        query: Query,
        context: RetrievedContext,
        trace_id: str,
    ) -> AsyncIterator[str]:
        async def _op():
            return await self._client.aio.models.generate_content_stream(
                model=self._model.name,
                contents=_build_user_content(query, context),
                config=self._config(),
            )

        try:
            stream = await run_with_retry(
                provider="gemini",
                operation=_op,
                timeout_seconds=self._timeout_seconds,
                max_attempts=self._retry_max_attempts,
                backoff_min_seconds=self._retry_backoff_min_seconds,
                backoff_max_seconds=self._retry_backoff_max_seconds,
            )
        except Exception as e:
            raise GenerationError(f"Gemini stream failed: {e}") from e

        return self._yield_chunks(stream)

    @staticmethod
    async def _yield_chunks(stream: Any) -> AsyncIterator[str]:
        async for chunk in stream:
            text = getattr(chunk, "text", None)
            if text:
                yield text
