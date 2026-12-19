"""
Unit tests for IngestDocumentUseCase.

Refactor 1: uses explicit DocumentIndexerPort (no getattr convention).
"""

import pytest
from unittest.mock import AsyncMock

from application.ingest_document import IngestDocumentUseCase
from application.dtos import IngestDocumentRequest
from domain.entities import IngestionRecord
from domain.events import DocumentIngested
from domain.exceptions import DocumentAlreadyExistsError


def _make_use_case(document_store=None, indexer=None, event_bus=None):
    return IngestDocumentUseCase(
        document_store=document_store or AsyncMock(),
        indexer=indexer or AsyncMock(),
        event_bus=event_bus or AsyncMock(),
    )


def _make_indexer(chunk_count: int = 5):
    indexer = AsyncMock()
    async def fake_index(doc):
        return IngestionRecord(
            document_id=doc.id, source_uri=doc.source_uri, chunk_count=chunk_count
        )
    indexer.index.side_effect = fake_index
    return indexer


class TestIngestDocumentUseCase:
    @pytest.mark.asyncio
    async def test_saves_document_then_indexes(self):
        store = AsyncMock()
        store.exists = AsyncMock(return_value=False)
        indexer = _make_indexer(chunk_count=5)

        uc = _make_use_case(document_store=store, indexer=indexer)
        result = await uc.execute(
            IngestDocumentRequest(content="Hello world.", source_uri="file://x.txt")
        )

        store.save.assert_called_once()
        indexer.index.assert_called_once()
        assert result.chunk_count == 5

    @pytest.mark.asyncio
    async def test_document_indexed_is_same_object_as_saved(self):
        """The document passed to indexer must be the same object saved to store."""
        store = AsyncMock()
        indexer = AsyncMock()
        store.exists = AsyncMock(return_value=False)

        saved_docs = []
        indexed_docs = []

        async def capture_save(doc):
            saved_docs.append(doc)

        async def capture_index(doc):
            indexed_docs.append(doc)
            return IngestionRecord(document_id=doc.id, source_uri=doc.source_uri, chunk_count=3)

        store.save.side_effect = capture_save
        indexer.index.side_effect = capture_index

        uc = _make_use_case(document_store=store, indexer=indexer)
        await uc.execute(IngestDocumentRequest(content="text", source_uri="file://y.txt"))

        assert saved_docs[0].id == indexed_docs[0].id

    @pytest.mark.asyncio
    async def test_duplicate_raises_before_any_io(self):
        store = AsyncMock()
        indexer = AsyncMock()
        store.exists = AsyncMock(return_value=True)

        uc = _make_use_case(document_store=store, indexer=indexer)

        with pytest.raises(DocumentAlreadyExistsError):
            await uc.execute(
                IngestDocumentRequest(content="text", source_uri="file://exists.txt")
            )

        store.save.assert_not_called()
        indexer.index.assert_not_called()

    @pytest.mark.asyncio
    async def test_event_published_with_correct_chunk_count(self):
        store = AsyncMock()
        indexer = _make_indexer(chunk_count=7)
        event_bus = AsyncMock()
        store.exists = AsyncMock(return_value=False)

        uc = _make_use_case(document_store=store, indexer=indexer, event_bus=event_bus)
        await uc.execute(IngestDocumentRequest(content="text", source_uri="file://z.txt"))

        event_bus.publish.assert_called_once()
        event = event_bus.publish.call_args[0][0]
        assert isinstance(event, DocumentIngested)
        assert event.chunk_count == 7

    @pytest.mark.asyncio
    async def test_event_not_published_on_duplicate(self):
        store = AsyncMock()
        event_bus = AsyncMock()
        store.exists = AsyncMock(return_value=True)

        uc = _make_use_case(document_store=store, event_bus=event_bus)

        with pytest.raises(DocumentAlreadyExistsError):
            await uc.execute(
                IngestDocumentRequest(content="text", source_uri="file://dup.txt")
            )

        event_bus.publish.assert_not_called()
