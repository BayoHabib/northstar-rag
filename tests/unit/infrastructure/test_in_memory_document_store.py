from __future__ import annotations

import pytest

from domain.entities import Document
from infrastructure.persistence.in_memory_document_store import InMemoryDocumentStore


@pytest.mark.asyncio
async def test_save_exists_get_and_count() -> None:
    store = InMemoryDocumentStore()
    doc = Document(content="hello", source_uri="file://doc-1", metadata={"k": "v"})

    await store.save(doc)

    assert store.count == 1
    assert await store.exists("file://doc-1") is True
    loaded = await store.get_by_id(doc.id)
    assert loaded is not None
    assert loaded.source_uri == "file://doc-1"
    assert loaded.metadata["k"] == "v"


@pytest.mark.asyncio
async def test_delete_removes_document_and_uri_mapping() -> None:
    store = InMemoryDocumentStore()
    doc = Document(content="hello", source_uri="file://doc-2")
    await store.save(doc)

    await store.delete(doc.id)

    assert store.count == 0
    assert await store.exists("file://doc-2") is False
    assert await store.get_by_id(doc.id) is None


@pytest.mark.asyncio
async def test_delete_missing_document_is_noop() -> None:
    store = InMemoryDocumentStore()

    await store.delete("missing-id")

    assert store.count == 0
