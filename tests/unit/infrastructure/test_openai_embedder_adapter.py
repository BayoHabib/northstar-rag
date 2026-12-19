from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from infrastructure.llm.openai_embedder_adapter import (
    OpenAIEmbedderAdapter,
    _BATCH_SIZE,
)


def _embedding_item(index: int, values: list[float]) -> SimpleNamespace:
    return SimpleNamespace(index=index, embedding=values)


class TestOpenAIEmbedderAdapter:
    @pytest.mark.asyncio
    async def test_embed_returns_single_vector(self):
        client = MagicMock()
        client.embeddings.create = AsyncMock(
            return_value=SimpleNamespace(data=[_embedding_item(0, [0.1, 0.2, 0.3])])
        )
        adapter = OpenAIEmbedderAdapter(client=client, model="text-embedding-3-small")

        vector = await adapter.embed("What is RAG?")

        assert vector == [0.1, 0.2, 0.3]
        kwargs = client.embeddings.create.call_args.kwargs
        assert kwargs["model"] == "text-embedding-3-small"
        assert kwargs["input"] == "What is RAG?"

    @pytest.mark.asyncio
    async def test_embed_wraps_unexpected_exceptions(self):
        client = MagicMock()
        client.embeddings.create = AsyncMock(side_effect=RuntimeError("provider crashed"))
        adapter = OpenAIEmbedderAdapter(client=client)

        with pytest.raises(RuntimeError, match="OpenAI embedding failed"):
            await adapter.embed("q")

    @pytest.mark.asyncio
    async def test_embed_batch_returns_empty_for_empty_input(self):
        client = MagicMock()
        client.embeddings.create = AsyncMock()
        adapter = OpenAIEmbedderAdapter(client=client)

        vectors = await adapter.embed_batch([])

        assert vectors == []
        client.embeddings.create.assert_not_called()

    @pytest.mark.asyncio
    async def test_embed_batch_splits_large_inputs_and_preserves_order(self):
        client = MagicMock()
        adapter = OpenAIEmbedderAdapter(client=client)

        first_batch_vectors = [[1.0]] * _BATCH_SIZE
        second_batch_vectors = [[2.0]]
        adapter._embed_batch_chunk = AsyncMock(
            side_effect=[first_batch_vectors, second_batch_vectors]
        )

        texts = [f"chunk-{i}" for i in range(_BATCH_SIZE + 1)]
        vectors = await adapter.embed_batch(texts)

        assert len(vectors) == _BATCH_SIZE + 1
        assert vectors[0] == [1.0]
        assert vectors[-1] == [2.0]
        assert adapter._embed_batch_chunk.await_count == 2
        assert adapter._embed_batch_chunk.await_args_list[0].args[0] == texts[:_BATCH_SIZE]
        assert adapter._embed_batch_chunk.await_args_list[1].args[0] == texts[_BATCH_SIZE:]

    @pytest.mark.asyncio
    async def test_embed_batch_chunk_sorts_api_results_by_index(self):
        client = MagicMock()
        client.embeddings.create = AsyncMock(
            return_value=SimpleNamespace(
                data=[
                    _embedding_item(index=2, values=[0.3]),
                    _embedding_item(index=0, values=[0.1]),
                    _embedding_item(index=1, values=[0.2]),
                ]
            )
        )
        adapter = OpenAIEmbedderAdapter(client=client)

        vectors = await adapter._embed_batch_chunk(["a", "b", "c"])

        assert vectors == [[0.1], [0.2], [0.3]]