from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from domain.entities import Document, Query
from domain.exceptions import IngestionError, RetrievalError


def _make_adapter(client, embedder):
    from infrastructure.vectorstore.qdrant_adapter import QdrantRetrieverAdapter

    return QdrantRetrieverAdapter(
        client=client,
        embedder=embedder,
        collection="rag_docs",
        vector_size=3,
        chunk_size=64,
        chunk_overlap=8,
    )


class TestQdrantRetrieverAdapter:
    @pytest.mark.asyncio
    async def test_ensure_collection_creates_when_missing_and_then_caches(self):
        client = SimpleNamespace(
            get_collections=AsyncMock(return_value=SimpleNamespace(collections=[])),
            create_collection=AsyncMock(),
        )
        embedder = SimpleNamespace(embed=AsyncMock(), embed_batch=AsyncMock())

        adapter = _make_adapter(client, embedder)
        await adapter._ensure_collection()
        await adapter._ensure_collection()

        client.create_collection.assert_awaited_once()
        assert adapter._collection_ready is True

    @pytest.mark.asyncio
    async def test_retrieve_wraps_embedding_errors(self):
        client = SimpleNamespace(
            get_collections=AsyncMock(return_value=SimpleNamespace(collections=[SimpleNamespace(name="rag_docs")])),
            query_points=AsyncMock(),
        )
        embedder = SimpleNamespace(embed=AsyncMock(side_effect=RuntimeError("embed failed")))
        adapter = _make_adapter(client, embedder)

        with pytest.raises(RetrievalError, match="Embedding failed"):
            await adapter.retrieve(Query(text="How do returns work?"))

    @pytest.mark.asyncio
    async def test_retrieve_wraps_qdrant_query_errors(self):
        client = SimpleNamespace(
            get_collections=AsyncMock(return_value=SimpleNamespace(collections=[SimpleNamespace(name="rag_docs")])),
            query_points=AsyncMock(side_effect=RuntimeError("search down")),
        )
        embedder = SimpleNamespace(embed=AsyncMock(return_value=[0.1, 0.2, 0.3]))
        adapter = _make_adapter(client, embedder)

        with pytest.raises(RetrievalError, match="Qdrant search failed"):
            await adapter.retrieve(Query(text="Warranty terms"), top_k=3)

    @pytest.mark.asyncio
    async def test_index_wraps_cleanup_errors(self):
        client = SimpleNamespace(
            get_collections=AsyncMock(return_value=SimpleNamespace(collections=[SimpleNamespace(name="rag_docs")])),
            delete=AsyncMock(side_effect=RuntimeError("delete failed")),
            upsert=AsyncMock(),
        )
        embedder = SimpleNamespace(embed_batch=AsyncMock(return_value=[[0.1, 0.2, 0.3]]))
        adapter = _make_adapter(client, embedder)
        adapter._chunk_text = lambda _doc: [
            {"text": "Returns in 30 days.", "chunk_index": 0, "start_char": 0, "end_char": 19}
        ]

        with pytest.raises(IngestionError, match="Qdrant cleanup failed"):
            await adapter.index(Document(content="Returns in 30 days.", source_uri="kb://returns", id="doc-1"))

    @pytest.mark.asyncio
    async def test_index_upserts_points_with_expected_payload_and_count(self):
        client = SimpleNamespace(
            get_collections=AsyncMock(return_value=SimpleNamespace(collections=[SimpleNamespace(name="rag_docs")])),
            delete=AsyncMock(),
            upsert=AsyncMock(),
        )
        embedder = SimpleNamespace(embed_batch=AsyncMock(return_value=[[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]]))
        adapter = _make_adapter(client, embedder)
        adapter._chunk_text = lambda _doc: [
            {"text": "c1", "chunk_index": 0, "start_char": 0, "end_char": 2},
            {"text": "c2", "chunk_index": 1, "start_char": 3, "end_char": 5},
        ]

        record = await adapter.index(
            Document(
                content="c1 c2",
                source_uri="kb://returns",
                id="doc-1",
                metadata={"locale": "en-US"},
            )
        )

        assert record.chunk_count == 2
        kwargs = client.upsert.await_args.kwargs
        assert kwargs["collection_name"] == "rag_docs"
        assert len(kwargs["points"]) == 2
        assert kwargs["points"][0].payload["locale"] == "en-US"
        assert kwargs["points"][0].payload["source_uri"] == "kb://returns"

    def test_hit_to_chunk_normalizes_score_and_filters_internal_metadata(self):
        from infrastructure.vectorstore.qdrant_adapter import QdrantRetrieverAdapter

        hit = SimpleNamespace(
            id="point-1",
            score=-1.0,
            payload={
                "content": "Warranty valid one year.",
                "source_id": "warranty-policy",
                "source_uri": "kb://warranty",
                "chunk_index": 4,
                "start_char": 20,
                "end_char": 60,
                "locale": "en-US",
            },
        )

        chunk = QdrantRetrieverAdapter._hit_to_chunk(hit)

        assert chunk.source_id == "warranty-policy"
        assert chunk.relevance_score.value == 0.0
        assert chunk.position is not None
        assert chunk.position.chunk_index == 4
        assert chunk.metadata == {"locale": "en-US"}
