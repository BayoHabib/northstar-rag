from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from domain.entities import Document, Query
from domain.exceptions import RetrievalError


class TestHaystackRetrieverAdapter:
    @pytest.mark.asyncio
    async def test_retrieve_uses_default_top_k_when_input_is_zero(self):
        pytest.importorskip("haystack")
        from infrastructure.retrieval.haystack_retriever_adapter import HaystackRetrieverAdapter

        adapter = HaystackRetrieverAdapter(top_k=7)
        pipeline = MagicMock()
        pipeline.run.return_value = {"retriever": {"documents": []}}
        adapter._query_pipeline = pipeline

        query = Query(text="Return policy")
        await adapter.retrieve(query, top_k=0)

        pipeline.run.assert_called_once_with(
            {"retriever": {"query": "Return policy", "top_k": 7}}
        )

    @pytest.mark.asyncio
    async def test_retrieve_wraps_pipeline_errors(self):
        pytest.importorskip("haystack")
        from infrastructure.retrieval.haystack_retriever_adapter import HaystackRetrieverAdapter

        adapter = HaystackRetrieverAdapter(top_k=5)
        pipeline = MagicMock()
        pipeline.run.side_effect = RuntimeError("pipeline broke")
        adapter._query_pipeline = pipeline

        with pytest.raises(RetrievalError, match="Haystack retrieval failed"):
            await adapter.retrieve(Query(text="What is your warranty?"))

    @pytest.mark.asyncio
    async def test_index_in_bm25_mode_returns_documents_written(self):
        pytest.importorskip("haystack")
        from infrastructure.retrieval.haystack_retriever_adapter import (
            HaystackDocument,
            HaystackRetrieverAdapter,
        )

        adapter = HaystackRetrieverAdapter(top_k=5)
        adapter._chunk_document = MagicMock(
            return_value=[
                HaystackDocument(
                    content="chunk-1",
                    meta={"source_id": "doc-1", "chunk_index": 0, "start_char": 0, "end_char": 7},
                ),
                HaystackDocument(
                    content="chunk-2",
                    meta={"source_id": "doc-1", "chunk_index": 1, "start_char": 8, "end_char": 15},
                ),
            ]
        )
        pipeline = MagicMock()
        pipeline.run.return_value = {"writer": {"documents_written": 2}}
        adapter._index_pipeline = pipeline

        document = Document(content="alpha beta", source_uri="kb://returns", id="doc-1")
        result = await adapter.index(document)

        assert result.document_id == "doc-1"
        assert result.source_uri == "kb://returns"
        assert result.chunk_count == 2
        pipeline.run.assert_called_once()

    def test_chunk_document_short_text_yields_single_chunk(self):
        pytest.importorskip("haystack")
        from infrastructure.retrieval.haystack_retriever_adapter import HaystackRetrieverAdapter

        document = Document(content="Short note.", source_uri="kb://short", id="doc-1")

        chunks = HaystackRetrieverAdapter._chunk_document(document)

        assert len(chunks) == 1
        assert chunks[0].meta["start_char"] == 0
        assert chunks[0].meta["end_char"] == len(document.content)

    def test_to_domain_chunk_clamps_score_and_filters_internal_metadata(self):
        pytest.importorskip("haystack")
        from infrastructure.retrieval.haystack_retriever_adapter import (
            HaystackDocument,
            HaystackRetrieverAdapter,
        )

        haystack_doc = HaystackDocument(
            content="Returns accepted",
            score=1.4,
            id="hs-1",
            meta={
                "source_id": "policy-returns",
                "chunk_index": 2,
                "start_char": 10,
                "end_char": 40,
                "source_uri": "kb://returns",
                "locale": "en-US",
            },
        )

        chunk = HaystackRetrieverAdapter._to_domain_chunk(haystack_doc)

        assert chunk.content == "Returns accepted"
        assert chunk.source_id == "policy-returns"
        assert chunk.relevance_score.value == 1.0
        assert chunk.position is not None
        assert chunk.position.chunk_index == 2
        assert chunk.metadata == {"source_uri": "kb://returns", "locale": "en-US"}
