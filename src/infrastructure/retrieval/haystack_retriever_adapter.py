"""
Haystack Retriever Adapter

Implements RetrieverPort using a Haystack pipeline.
Haystack is used here as a powerful retrieval pipeline builder.
It never appears in domain or application code.

The adapter also implements index() for the IngestDocumentUseCase.
This is an extension beyond the base RetrieverPort — the use case
uses getattr() to call it only if the adapter supports it.

Pipeline strategy: hybrid retrieval (BM25 sparse + dense embedding)
with reciprocal rank fusion. The specific pipeline is Haystack config —
it does not affect the contract.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from domain.entities import Document, IngestionRecord, Query, RetrievedChunk, RetrievedContext
from domain.exceptions import RetrievalError
from domain.value_objects import ChunkPosition, RelevanceScore

logger = logging.getLogger(__name__)

try:
    from haystack import Pipeline
    from haystack.components.embedders import (
        OpenAIDocumentEmbedder,
        OpenAITextEmbedder,
    )
    from haystack.components.retrievers.in_memory import (
        InMemoryBM25Retriever,
        InMemoryEmbeddingRetriever,
    )
    from haystack.components.writers import DocumentWriter
    from haystack.dataclasses import Document as HaystackDocument
    from haystack.document_stores.in_memory import InMemoryDocumentStore
    from haystack.utils import Secret
except ImportError as e:
    raise ImportError("haystack-ai package required for HaystackRetrieverAdapter") from e


class HaystackRetrieverAdapter:
    """
    Wraps a Haystack retrieval pipeline behind RetrieverPort.

    Uses InMemoryDocumentStore for local development.
    Swap to QdrantDocumentStore for production without touching application code.

    The adapter handles:
    - Haystack Document construction from domain Document.
    - Pipeline execution and result parsing.
    - Mapping Haystack scores → domain RelevanceScore.
    - Exception wrapping → RetrievalError.
    """

    def __init__(
        self,
        document_store: Any | None = None,
        openai_api_key: str | None = None,
        openai_embedding_model: str = "text-embedding-3-small",
        top_k: int = 5,
    ) -> None:
        self._store = document_store or InMemoryDocumentStore()
        self._api_key = openai_api_key
        self._openai_embedding_model = openai_embedding_model
        self._default_top_k = top_k
        self._query_pipeline: Pipeline | None = None
        self._index_pipeline: Pipeline | None = None
        self._mode: str = "dense" if self._has_openai_key() else "bm25"

        if self._mode == "bm25":
            logger.info(
                "OPENAI_API_KEY not found for memory retrieval backend; using free BM25 fallback."
            )

    def _has_openai_key(self) -> bool:
        return bool(self._api_key or os.getenv("OPENAI_API_KEY"))

    def _openai_secret(self) -> Secret:
        if self._api_key:
            return Secret.from_token(self._api_key)
        return Secret.from_env_var("OPENAI_API_KEY")

    @property
    def _query_pipeline_lazy(self) -> Pipeline:
        if self._query_pipeline is None:
            self._query_pipeline = self._build_query_pipeline()
        return self._query_pipeline

    @property
    def _index_pipeline_lazy(self) -> Pipeline:
        if self._index_pipeline is None:
            self._index_pipeline = self._build_index_pipeline()
        return self._index_pipeline

    def _build_query_pipeline(self) -> Pipeline:
        pipeline = Pipeline()
        if self._mode == "dense":
            pipeline.add_component(
                "embedder",
                OpenAITextEmbedder(
                    api_key=self._openai_secret(),
                    model=self._openai_embedding_model,
                )
            )
            pipeline.add_component(
                "retriever",
                InMemoryEmbeddingRetriever(document_store=self._store),
            )
            pipeline.connect("embedder.embedding", "retriever.query_embedding")
        else:
            pipeline.add_component(
                "retriever",
                InMemoryBM25Retriever(document_store=self._store),
            )
        return pipeline

    def _build_index_pipeline(self) -> Pipeline:
        pipeline = Pipeline()
        if self._mode == "dense":
            pipeline.add_component(
                "embedder",
                OpenAIDocumentEmbedder(
                    api_key=self._openai_secret(),
                    model=self._openai_embedding_model,
                )
            )
        pipeline.add_component("writer", DocumentWriter(document_store=self._store))
        if self._mode == "dense":
            pipeline.connect("embedder.documents", "writer.documents")
        return pipeline

    async def retrieve(self, query: Query, top_k: int = 5) -> RetrievedContext:
        """Satisfies RetrieverPort. Runs the Haystack query pipeline."""
        effective_top_k = top_k or self._default_top_k

        try:
            if self._mode == "dense":
                result = self._query_pipeline_lazy.run(
                    {
                        "embedder": {"text": query.text},
                        "retriever": {"top_k": effective_top_k},
                    }
                )
            else:
                result = self._query_pipeline_lazy.run(
                    {
                        "retriever": {"query": query.text, "top_k": effective_top_k},
                    }
                )
        except Exception as e:
            raise RetrievalError(f"Haystack retrieval failed: {e}") from e

        raw_docs = result.get("retriever", {}).get("documents", [])
        chunks = [self._to_domain_chunk(doc) for doc in raw_docs]

        logger.debug(
            "Retrieved %d chunks for query_id=%s (top_k=%d)",
            len(chunks), query.id, effective_top_k,
        )

        return RetrievedContext(query=query, chunks=chunks)

    async def index(self, document: Document) -> IngestionRecord:
        """
        Extension method for ingestion. Called via getattr() in IngestDocumentUseCase.
        Chunks the document (Haystack's DocumentSplitter can be added to the pipeline)
        and writes embeddings to the document store.
        """
        haystack_docs = self._chunk_document(document)

        try:
            if self._mode == "dense":
                result = self._index_pipeline_lazy.run({"embedder": {"documents": haystack_docs}})
            else:
                result = self._index_pipeline_lazy.run({"writer": {"documents": haystack_docs}})
        except Exception as e:
            from domain.exceptions import IngestionError
            raise IngestionError(f"Haystack indexing failed: {e}") from e

        written_count = result.get("writer", {}).get("documents_written", len(haystack_docs))
        logger.info(
            "Indexed document source_uri=%s into %d chunks",
            document.source_uri, written_count,
        )

        return IngestionRecord(
            document_id=document.id,
            source_uri=document.source_uri,
            chunk_count=written_count,
        )

    @staticmethod
    def _chunk_document(document: Document) -> list[HaystackDocument]:
        """
        Naive fixed-size chunking for now.
        Replace with Haystack's DocumentSplitter component when needed —
        this is a local implementation detail of the adapter.
        """
        chunk_size = 512
        overlap = 64
        text = document.content
        chunks = []
        start = 0
        idx = 0

        while start < len(text):
            end = min(start + chunk_size, len(text))
            chunk_text = text[start:end]
            chunks.append(
                HaystackDocument(
                    content=chunk_text,
                    meta={
                        "source_id": document.id,
                        "source_uri": document.source_uri,
                        "chunk_index": idx,
                        "start_char": start,
                        "end_char": end,
                        **document.metadata,
                    },
                )
            )
            if end == len(text):
                break
            start = end - overlap
            idx += 1

        return chunks

    @staticmethod
    def _to_domain_chunk(doc: HaystackDocument) -> RetrievedChunk:
        """Maps a Haystack Document → domain RetrievedChunk."""
        raw_score = doc.score if doc.score is not None else 0.0
        # Haystack cosine scores can be > 1 in some configs; clamp.
        clamped = max(0.0, min(1.0, float(raw_score)))

        meta = doc.meta or {}
        position = None
        if "chunk_index" in meta:
            position = ChunkPosition(
                document_id=meta.get("source_id", ""),
                chunk_index=meta["chunk_index"],
                start_char=meta.get("start_char", 0),
                end_char=meta.get("end_char", 0),
            )

        return RetrievedChunk(
            content=doc.content or "",
            source_id=meta.get("source_id", doc.id or ""),
            relevance_score=RelevanceScore(clamped),
            position=position,
            metadata={k: v for k, v in meta.items()
                      if k not in ("source_id", "chunk_index", "start_char", "end_char")},
        )
