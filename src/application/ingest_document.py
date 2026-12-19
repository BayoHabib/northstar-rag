"""
IngestDocumentUseCase — UC-02.

Dependencies are now explicit:
- DocumentStorePort:  persists the raw document.
- DocumentIndexerPort: chunks, embeds, and writes to the retrieval backend.
- EventBusPort:       publishes DocumentIngested.

The hidden getattr(retriever, "index") convention is fully removed.
Both HaystackRetrieverAdapter and QdrantRetrieverAdapter implement
DocumentIndexerPort directly — no magic required.
"""

from __future__ import annotations

from application.dtos import IngestDocumentRequest, IngestDocumentResponse
from domain.entities import Document
from domain.events import DocumentIngested
from domain.exceptions import DocumentAlreadyExistsError
from domain.ports.event_bus import EventBusPort
from domain.ports.retriever import DocumentIndexerPort, DocumentStorePort


class IngestDocumentUseCase:
    def __init__(
        self,
        document_store: DocumentStorePort,
        indexer: DocumentIndexerPort,
        event_bus: EventBusPort,
    ) -> None:
        self._document_store = document_store
        self._indexer = indexer
        self._event_bus = event_bus

    async def execute(self, request: IngestDocumentRequest) -> IngestDocumentResponse:
        if await self._document_store.exists(request.source_uri):
            raise DocumentAlreadyExistsError(request.source_uri)

        document = Document(
            content=request.content,
            source_uri=request.source_uri,
            metadata=request.metadata,
        )

        await self._document_store.save(document)

        # Explicit port call — no getattr, no convention.
        record = await self._indexer.index(document)

        await self._event_bus.publish(
            DocumentIngested(
                document_id=document.id,
                source_uri=document.source_uri,
                chunk_count=record.chunk_count,
            )
        )

        return IngestDocumentResponse(
            document_id=document.id,
            source_uri=document.source_uri,
            chunk_count=record.chunk_count,
        )
