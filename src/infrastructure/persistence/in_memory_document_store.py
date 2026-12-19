"""
InMemoryDocumentStore — development/test implementation of DocumentStorePort.

Stores Document objects by ID and source_uri.
No persistence between restarts — production uses PostgresDocumentStore.
"""

from __future__ import annotations

import logging

from domain.entities import Document

logger = logging.getLogger(__name__)


class InMemoryDocumentStore:
    """Satisfies DocumentStorePort structurally (Protocol)."""

    def __init__(self) -> None:
        self._by_id: dict[str, Document] = {}
        self._by_uri: dict[str, str] = {}   # uri → document_id

    async def save(self, document: Document) -> None:
        self._by_id[document.id] = document
        self._by_uri[document.source_uri] = document.id
        logger.debug("DocumentStore: saved document_id=%s uri=%s", document.id, document.source_uri)

    async def exists(self, source_uri: str) -> bool:
        return source_uri in self._by_uri

    async def get_by_id(self, document_id: str) -> Document | None:
        return self._by_id.get(document_id)

    async def delete(self, document_id: str) -> None:
        doc = self._by_id.pop(document_id, None)
        if doc:
            self._by_uri.pop(doc.source_uri, None)
            logger.debug("DocumentStore: deleted document_id=%s", document_id)

    @property
    def count(self) -> int:
        return len(self._by_id)
