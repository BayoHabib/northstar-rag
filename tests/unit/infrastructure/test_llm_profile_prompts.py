from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from domain.entities import Query, RetrievedChunk, RetrievedContext
from domain.value_objects import RelevanceScore


def _context() -> RetrievedContext:
    query = Query(text="How do profiles work?")
    return RetrievedContext(
        query=query,
        chunks=[
            RetrievedChunk(
                content="Profiles configure prompts and feature flags.",
                source_id="doc-1",
                relevance_score=RelevanceScore(0.9),
            )
        ],
    )


def _openai_response():
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=3),
    )


def _gemini_response():
    return SimpleNamespace(
        text="ok",
        usage_metadata=SimpleNamespace(
            prompt_token_count=10,
            candidates_token_count=3,
        ),
    )


async def _empty_openai_stream():
    if False:
        yield None


async def _empty_gemini_stream():
    if False:
        yield None


class TestOpenAIProfilePrompt:
    @pytest.mark.asyncio
    async def test_generate_uses_injected_system_prompt(self):
        pytest.importorskip("openai")
        from infrastructure.llm.openai_adapter import OpenAIAdapter

        client = MagicMock()
        client.chat.completions.create = AsyncMock(return_value=_openai_response())
        adapter = OpenAIAdapter(client=client, system_prompt="CUSTOM PROFILE PROMPT")
        context = _context()

        await adapter.generate(context.query, context, trace_id="trace-1")

        messages = client.chat.completions.create.call_args.kwargs["messages"]
        assert messages[0] == {"role": "system", "content": "CUSTOM PROFILE PROMPT"}

    @pytest.mark.asyncio
    async def test_stream_uses_injected_system_prompt(self):
        pytest.importorskip("openai")
        from infrastructure.llm.openai_adapter import OpenAIAdapter

        client = MagicMock()
        client.chat.completions.create = AsyncMock(return_value=_empty_openai_stream())
        adapter = OpenAIAdapter(client=client, system_prompt="CUSTOM PROFILE PROMPT")
        context = _context()

        await adapter.stream(context.query, context, trace_id="trace-1")

        messages = client.chat.completions.create.call_args.kwargs["messages"]
        assert messages[0] == {"role": "system", "content": "CUSTOM PROFILE PROMPT"}


class TestAnthropicProfilePrompt:
    @pytest.mark.asyncio
    async def test_generate_uses_injected_system_prompt(self):
        pytest.importorskip("anthropic")
        from infrastructure.llm.anthropic_adapter import AnthropicAdapter

        response = SimpleNamespace(
            content=[SimpleNamespace(text="ok")],
            usage=SimpleNamespace(input_tokens=10, output_tokens=3),
        )
        client = MagicMock()
        client.messages.create = AsyncMock(return_value=response)
        adapter = AnthropicAdapter(client=client, system_prompt="CUSTOM PROFILE PROMPT")
        context = _context()

        await adapter.generate(context.query, context, trace_id="trace-1")

        assert client.messages.create.call_args.kwargs["system"] == "CUSTOM PROFILE PROMPT"

    @pytest.mark.asyncio
    async def test_stream_uses_injected_system_prompt(self):
        pytest.importorskip("anthropic")
        from infrastructure.llm.anthropic_adapter import AnthropicAdapter

        client = MagicMock()
        client.messages.stream = MagicMock(return_value=object())
        adapter = AnthropicAdapter(client=client, system_prompt="CUSTOM PROFILE PROMPT")
        context = _context()

        await adapter.stream(context.query, context, trace_id="trace-1")

        assert client.messages.stream.call_args.kwargs["system"] == "CUSTOM PROFILE PROMPT"


class TestGeminiProfilePrompt:
    @pytest.mark.asyncio
    async def test_generate_uses_injected_system_prompt(self):
        pytest.importorskip("google.genai")
        from infrastructure.llm.gemini_adapter import GeminiAdapter

        client = MagicMock()
        client.aio.models.generate_content = AsyncMock(return_value=_gemini_response())
        adapter = GeminiAdapter(client=client, system_prompt="CUSTOM PROFILE PROMPT")
        context = _context()

        answer = await adapter.generate(context.query, context, trace_id="trace-1")

        config = client.aio.models.generate_content.call_args.kwargs["config"]
        assert config.system_instruction == "CUSTOM PROFILE PROMPT"
        assert answer.text == "ok"
        assert answer.model.provider == "gemini"

    @pytest.mark.asyncio
    async def test_stream_uses_injected_system_prompt(self):
        pytest.importorskip("google.genai")
        from infrastructure.llm.gemini_adapter import GeminiAdapter

        client = MagicMock()
        client.aio.models.generate_content_stream = AsyncMock(
            return_value=_empty_gemini_stream()
        )
        adapter = GeminiAdapter(client=client, system_prompt="CUSTOM PROFILE PROMPT")
        context = _context()

        await adapter.stream(context.query, context, trace_id="trace-1")

        config = client.aio.models.generate_content_stream.call_args.kwargs["config"]
        assert config.system_instruction == "CUSTOM PROFILE PROMPT"
