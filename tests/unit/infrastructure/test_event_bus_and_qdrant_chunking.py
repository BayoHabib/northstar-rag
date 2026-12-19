from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from domain.entities import Document, Query
from domain.events import DocumentIngested
from infrastructure.persistence.in_memory_event_bus import InMemoryEventBus
from infrastructure.vectorstore.qdrant_adapter import QdrantRetrieverAdapter


@pytest.mark.asyncio
async def test_event_bus_drain_flushes_fire_and_forget_handlers():
    bus = InMemoryEventBus(fire_and_forget=True)
    seen: list[str] = []

    async def handler(event):
        await asyncio.sleep(0.01)
        seen.append(event.source_uri)

    bus.subscribe(DocumentIngested, handler)

    await bus.publish(DocumentIngested(source_uri="doc://one", chunk_count=1))
    assert bus.pending_count() >= 1

    await bus.drain(timeout=1.0)

    assert seen == ["doc://one"]
    assert bus.pending_count() == 0


@pytest.mark.asyncio
async def test_event_bus_drain_cancels_hanging_handlers_on_timeout():
    bus = InMemoryEventBus(fire_and_forget=True)

    async def handler(_event):
        await asyncio.sleep(10)

    bus.subscribe(DocumentIngested, handler)

    await bus.publish(DocumentIngested(source_uri="doc://slow", chunk_count=1))
    await bus.drain(timeout=0.01)

    assert bus.pending_count() == 0


class _FakeEmbedder:
    async def embed(self, _text: str):
        return [0.0, 0.0, 0.0]


class _FakeQdrantClient:
    def __init__(self) -> None:
        self.get_collections_calls = 0

    async def get_collections(self):
        self.get_collections_calls += 1
        return SimpleNamespace(collections=[SimpleNamespace(name="rag_documents")])

    async def query_points(self, **_kwargs):
        return SimpleNamespace(points=[])


@pytest.mark.asyncio
async def test_qdrant_collection_check_is_cached_after_first_retrieve():
    adapter = QdrantRetrieverAdapter(
        client=_FakeQdrantClient(),
        embedder=_FakeEmbedder(),
        collection="rag_documents",
        vector_size=3,
        chunk_size=80,
        chunk_overlap=16,
    )

    query = Query(text="What is your return policy?")
    await adapter.retrieve(query)
    await adapter.retrieve(query)

    assert adapter._client.get_collections_calls == 1


def test_chunking_prefers_boundaries_near_chunk_end():
    adapter = QdrantRetrieverAdapter(
        client=_FakeQdrantClient(),
        embedder=_FakeEmbedder(),
        collection="rag_documents",
        vector_size=3,
        chunk_size=60,
        chunk_overlap=10,
    )

    document = Document(
        source_uri="kb://returns",
        content=(
            "Our return window is 30 days from purchase. "
            "Items must be unused and in original packaging. "
            "Contact support@example.com to start a return."
        ),
    )

    chunks = adapter._chunk_text(document)

    assert len(chunks) >= 2

    for chunk in chunks[:-1]:
        boundary_char = document.content[chunk["end_char"]]
        assert boundary_char.isspace() or boundary_char in "\n\r"
