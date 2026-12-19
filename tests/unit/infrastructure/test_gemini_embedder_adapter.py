from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest


def _embedding_response(*vectors: list[float]):
    return SimpleNamespace(
        embeddings=[SimpleNamespace(values=vector) for vector in vectors],
    )


class TestGeminiEmbedderAdapter:
    @pytest.mark.asyncio
    async def test_embed_uses_query_task_type(self):
        pytest.importorskip("google.genai")
        from infrastructure.llm.gemini_embedder_adapter import GeminiEmbedderAdapter

        client = MagicMock()
        client.aio.models.embed_content = AsyncMock(
            return_value=_embedding_response([0.1, 0.2, 0.3])
        )
        adapter = GeminiEmbedderAdapter(client=client, output_dimensionality=768)

        vector = await adapter.embed("What is retrieval?")

        assert vector == [0.1, 0.2, 0.3]
        kwargs = client.aio.models.embed_content.call_args.kwargs
        assert kwargs["model"] == "gemini-embedding-001"
        assert kwargs["contents"] == "What is retrieval?"
        assert kwargs["config"].task_type == "RETRIEVAL_QUERY"
        assert kwargs["config"].output_dimensionality == 768

    @pytest.mark.asyncio
    async def test_embed_batch_uses_document_task_type(self):
        pytest.importorskip("google.genai")
        from infrastructure.llm.gemini_embedder_adapter import GeminiEmbedderAdapter

        client = MagicMock()
        client.aio.models.embed_content = AsyncMock(
            return_value=_embedding_response([0.1, 0.2], [0.3, 0.4])
        )
        adapter = GeminiEmbedderAdapter(client=client, output_dimensionality=1024)

        vectors = await adapter.embed_batch(["doc one", "doc two"])

        assert vectors == [[0.1, 0.2], [0.3, 0.4]]
        kwargs = client.aio.models.embed_content.call_args.kwargs
        assert kwargs["contents"] == ["doc one", "doc two"]
        assert kwargs["config"].task_type == "RETRIEVAL_DOCUMENT"
        assert kwargs["config"].output_dimensionality == 1024