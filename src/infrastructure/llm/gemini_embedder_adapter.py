"""
Gemini Embedder Adapter

Implements EmbedderPort using the Google Gen AI SDK.
Used by QdrantRetrieverAdapter for both query embedding (retrieve)
and document chunk embedding (index) when EMBEDDING_PROVIDER=gemini.
"""

from __future__ import annotations

import logging

from domain.ports.retriever import EmbedderPort

logger = logging.getLogger(__name__)

try:
    from google import genai
    from google.genai import types
except ImportError as exc:
    raise ImportError("google-genai package required for GeminiEmbedderAdapter") from exc


class GeminiEmbedderAdapter(EmbedderPort):
    def __init__(
        self,
        client: genai.Client,
        model: str = "gemini-embedding-001",
        output_dimensionality: int | None = 1536,
    ) -> None:
        self._client = client
        self._model = model
        self._output_dimensionality = output_dimensionality

    def _config(self, task_type: str) -> types.EmbedContentConfig:
        return types.EmbedContentConfig(
            task_type=task_type,
            output_dimensionality=self._output_dimensionality,
        )

    async def embed(self, text: str) -> list[float]:
        try:
            response = await self._client.aio.models.embed_content(
                model=self._model,
                contents=text,
                config=self._config("RETRIEVAL_QUERY"),
            )
        except Exception as exc:
            raise RuntimeError(f"Gemini embedding failed: {exc}") from exc

        embeddings = response.embeddings or []
        if not embeddings or not embeddings[0].values:
            raise RuntimeError("Gemini embedding response did not contain vector values.")
        return embeddings[0].values

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        try:
            response = await self._client.aio.models.embed_content(
                model=self._model,
                contents=texts,
                config=self._config("RETRIEVAL_DOCUMENT"),
            )
        except Exception as exc:
            raise RuntimeError(f"Gemini batch embedding failed: {exc}") from exc

        embeddings = response.embeddings or []
        if len(embeddings) != len(texts):
            raise RuntimeError(
                "Gemini batch embedding response size did not match input size."
            )

        vectors: list[list[float]] = []
        for embedding in embeddings:
            if not embedding.values:
                raise RuntimeError(
                    "Gemini batch embedding response contained an empty vector."
                )
            vectors.append(embedding.values)

        return vectors