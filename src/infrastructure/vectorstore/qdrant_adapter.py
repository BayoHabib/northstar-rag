"""
Qdrant Retriever Adapter

Production RetrieverPort backed by Qdrant vector store.
Replaces HaystackRetrieverAdapter (InMemory) when QDRANT_URL is configured.

This adapter implements the same RetrieverPort contract as the Haystack adapter.
Swapping from development → production is a wiring change in container.py,
not a code change in any use case.

Responsibilities owned here (NOT in use cases or domain):
- Qdrant collection management and upsert.
- Embedding generation via EmbedderPort (injected).
- Score normalization (Qdrant returns cosine similarity in [-1, 1] → [0, 1]).
- Payload → domain chunk mapping.
- Exception wrapping → RetrievalError / IngestionError.
- Chunking strategy for document indexing.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import uuid
from typing import Any

from domain.entities import Document, IngestionRecord, Query, RetrievedChunk, RetrievedContext
from domain.exceptions import IngestionError, RetrievalError
from domain.ports.retriever import EmbedderPort
from domain.value_objects import ChunkPosition, RelevanceScore

logger = logging.getLogger(__name__)

try:
    from qdrant_client import AsyncQdrantClient
    from qdrant_client.http import models as qmodels
except ImportError as exc:
    raise ImportError("qdrant-client package required for QdrantRetrieverAdapter") from exc


class QdrantRetrieverAdapter:
    """
    Production retriever backed by Qdrant.
    Satisfies RetrieverPort structurally.
    Also exposes index() for IngestDocumentUseCase (via getattr).

    Constructor args:
        client:       Injected AsyncQdrantClient — already configured with URL/key.
        embedder:     EmbedderPort — used to embed queries and document chunks.
        collection:   Qdrant collection name. Created if absent.
        vector_size:  Dimension of embedding vectors (must match embedder output).
        chunk_size:   Max characters per chunk during ingestion.
        chunk_overlap: Character overlap between consecutive chunks.
    """

    def __init__(
        self,
        client: AsyncQdrantClient,
        embedder: EmbedderPort,
        collection: str = "rag_documents",
        vector_size: int = 1536,        # OpenAI text-embedding-3-small default
        chunk_size: int = 512,
        chunk_overlap: int = 64,
    ) -> None:
        self._client = client
        self._embedder = embedder
        self._collection = collection
        self._vector_size = vector_size
        self._chunk_size = chunk_size
        self._chunk_overlap = chunk_overlap
        self._collection_ready = False
        self._collection_lock = asyncio.Lock()

    # ------------------------------------------------------------------
    # RetrieverPort
    # ------------------------------------------------------------------

    async def retrieve(self, query: Query, top_k: int = 5) -> RetrievedContext:
        """
        Embeds the query and performs approximate nearest-neighbour search.
        Returns a RetrievedContext with scored domain chunks.
        """
        await self._ensure_collection()

        try:
            query_vector = await self._embedder.embed(query.text)
        except Exception as exc:
            raise RetrievalError(f"Embedding failed for query '{query.id}': {exc}") from exc

        try:
            result = await self._client.query_points(
                collection_name=self._collection,
                query=query_vector,
                limit=top_k,
                with_payload=True,
            )
            hits = result.points
        except Exception as exc:
            raise RetrievalError(f"Qdrant search failed: {exc}") from exc

        chunks = [self._hit_to_chunk(hit) for hit in hits]

        logger.debug(
            "Qdrant retrieved %d chunks for query_id=%s", len(chunks), query.id
        )
        return RetrievedContext(query=query, chunks=chunks)

    # ------------------------------------------------------------------
    # Indexing extension (called via getattr in IngestDocumentUseCase)
    # ------------------------------------------------------------------

    async def index(self, document: Document) -> IngestionRecord:
        """
        Chunks the document, embeds each chunk, and upserts into Qdrant.
        """
        await self._ensure_collection()
        raw_chunks = self._chunk_text(document)

        if not raw_chunks:
            raise IngestionError(
                f"Document '{document.source_uri}' produced zero chunks after splitting."
            )

        # Embed all chunks in one batch call (more efficient than one-by-one)
        try:
            texts = [c["text"] for c in raw_chunks]
            vectors = await self._embedder.embed_batch(texts)
        except Exception as exc:
            raise IngestionError(
                f"Batch embedding failed for document '{document.source_uri}': {exc}"
            ) from exc

        # Replace any previous chunks for the same source URI to keep the index idempotent
        # across API/container restarts where the in-memory document store is reset.
        try:
            await self._client.delete(
                collection_name=self._collection,
                points_selector=qmodels.FilterSelector(
                    filter=qmodels.Filter(
                        must=[
                            qmodels.FieldCondition(
                                key="source_uri",
                                match=qmodels.MatchValue(value=document.source_uri),
                            )
                        ]
                    )
                ),
                wait=True,
            )
        except Exception as exc:
            raise IngestionError(
                f"Qdrant cleanup failed for document '{document.source_uri}': {exc}"
            ) from exc

        points = [
            qmodels.PointStruct(
                id=self._stable_point_id(document.source_uri, chunk["chunk_index"], chunk["text"]),
                vector=vectors[i],
                payload={
                    "content":      chunk["text"],
                    "source_id":    document.id,
                    "source_uri":   document.source_uri,
                    "chunk_index":  chunk["chunk_index"],
                    "start_char":   chunk["start_char"],
                    "end_char":     chunk["end_char"],
                    **document.metadata,
                },
            )
            for i, chunk in enumerate(raw_chunks)
        ]

        try:
            await self._client.upsert(
                collection_name=self._collection,
                points=points,
                wait=True,      # wait for indexing to complete before returning
            )
        except Exception as exc:
            raise IngestionError(
                f"Qdrant upsert failed for document '{document.source_uri}': {exc}"
            ) from exc

        logger.info(
            "Indexed document source_uri=%s into %d chunks in collection '%s'",
            document.source_uri, len(points), self._collection,
        )

        return IngestionRecord(
            document_id=document.id,
            source_uri=document.source_uri,
            chunk_count=len(points),
        )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    async def _ensure_collection(self) -> None:
        """
        Creates the Qdrant collection if it doesn't exist.
        Idempotent — safe to call on every request in development.
        In production, create the collection as part of the deployment process.
        """
        if self._collection_ready:
            return

        async with self._collection_lock:
            if self._collection_ready:
                return

            try:
                existing = await self._client.get_collections()
                names = [c.name for c in existing.collections]
                if self._collection not in names:
                    await self._client.create_collection(
                        collection_name=self._collection,
                        vectors_config=qmodels.VectorParams(
                            size=self._vector_size,
                            distance=qmodels.Distance.COSINE,
                        ),
                    )
                    logger.info("Created Qdrant collection: %s", self._collection)
                self._collection_ready = True
            except Exception as exc:
                logger.warning("Could not verify/create Qdrant collection: %s", exc)

    def _chunk_text(self, document: Document) -> list[dict]:
        """
        Character-based chunking with semantic-boundary heuristics:
        - prefer sentence boundaries near the target cut
        - fallback to whitespace boundary
        - retain overlap for retrieval continuity
        """
        try:
            chunk_size = max(1, int(self._chunk_size))
            overlap = max(0, min(int(self._chunk_overlap), chunk_size - 1))
        except Exception:
            chunk_size = 512
            overlap = 64

        text = document.content
        chunks: list[dict] = []
        start = 0
        idx = 0

        while start < len(text):
            nominal_end = min(start + chunk_size, len(text))
            end = self._choose_chunk_end(text, start, nominal_end)
            if end <= start:
                end = nominal_end

            chunks.append({
                "text":        text[start:end],
                "chunk_index": idx,
                "start_char":  start,
                "end_char":    end,
            })

            if end == len(text):
                break

            next_start = max(0, end - overlap)
            if next_start <= start:
                next_start = start + 1
            start = next_start
            idx += 1

        return chunks

    @staticmethod
    def _choose_chunk_end(text: str, start: int, nominal_end: int) -> int:
        """Pick a chunk end close to nominal_end, favoring semantic boundaries."""
        if nominal_end >= len(text):
            return len(text)

        window_start = max(start + 1, nominal_end - 120)

        # Prefer punctuation followed by whitespace/newline.
        for i in range(nominal_end - 1, window_start - 1, -1):
            cur = text[i]
            nxt = text[i + 1] if i + 1 < len(text) else ""
            if cur in ".!?;:" and (nxt.isspace() or nxt == ""):
                return i + 1

        # Fallback to any whitespace boundary.
        for i in range(nominal_end - 1, window_start - 1, -1):
            if text[i].isspace():
                return i

        return nominal_end

    @staticmethod
    def _stable_point_id(source_uri: str, chunk_index: int, text: str) -> str:
        """Generate a deterministic UUID for a chunk so upserts remain idempotent."""
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{source_uri}:{chunk_index}:{digest}"))

    @staticmethod
    def _hit_to_chunk(hit: Any) -> RetrievedChunk:
        """
        Maps a Qdrant ScoredPoint → domain RetrievedChunk.

        Qdrant cosine similarity is in [-1, 1].
        Normalize to [0, 1] so RelevanceScore invariant is satisfied.
        """
        payload = hit.payload or {}
        raw_score = float(hit.score) if hit.score is not None else 0.0
        normalized = (raw_score + 1.0) / 2.0   # [-1,1] → [0,1]
        clamped = max(0.0, min(1.0, normalized))

        position = None
        if "chunk_index" in payload:
            position = ChunkPosition(
                document_id=payload.get("source_id", ""),
                chunk_index=payload["chunk_index"],
                start_char=payload.get("start_char", 0),
                end_char=payload.get("end_char", 0),
            )

        # Exclude internal keys from user-facing metadata
        _internal = {"content", "source_id", "source_uri", "chunk_index", "start_char", "end_char"}
        metadata = {k: v for k, v in payload.items() if k not in _internal}

        return RetrievedChunk(
            content=payload.get("content", ""),
            source_id=payload.get("source_id", str(hit.id)),
            relevance_score=RelevanceScore(clamped),
            position=position,
            metadata=metadata,
        )
