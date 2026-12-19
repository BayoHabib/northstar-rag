"""
Retrieval-related ports.

Three distinct responsibilities, four distinct ports:
- RetrieverPort:      query → chunks (hot path, called on every question)
- EmbedderPort:       text → vector (called during ingestion and retrieval)
- DocumentStorePort:  CRUD for raw documents (used during ingestion)
- DocumentIndexerPort: chunks, embeds, and indexes a Document into the retrieval backend

DocumentIndexerPort is separated from RetrieverPort because indexing and
retrieval have different performance profiles and future deployment candidates
(indexing → worker, retrieval → inline).
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities import Document, IngestionRecord, Query, RetrievedContext


@runtime_checkable
class RetrieverPort(Protocol):
    async def retrieve(self, query: Query, top_k: int = 5) -> RetrievedContext: ...


@runtime_checkable
class EmbedderPort(Protocol):
    async def embed(self, text: str) -> list[float]: ...
    async def embed_batch(self, texts: list[str]) -> list[list[float]]: ...


@runtime_checkable
class DocumentStorePort(Protocol):
    async def save(self, document: Document) -> None: ...
    async def exists(self, source_uri: str) -> bool: ...
    async def get_by_id(self, document_id: str) -> Document | None: ...
    async def delete(self, document_id: str) -> None: ...


@runtime_checkable
class DocumentIndexerPort(Protocol):
    """
    Chunks, embeds, and indexes a Document into the retrieval backend.

    Separated from RetrieverPort because indexing and retrieval have
    different performance profiles, lifecycle needs, and future
    deployment candidates (indexing → worker, retrieval → inline).

    Current implementations: HaystackRetrieverAdapter, QdrantRetrieverAdapter.
    Both implement this temporarily alongside RetrieverPort — a documented
    interim decision. A dedicated indexer adapter is the long-term target
    if ingestion volume justifies the separation.
    """
    async def index(self, document: Document) -> IngestionRecord: ...
