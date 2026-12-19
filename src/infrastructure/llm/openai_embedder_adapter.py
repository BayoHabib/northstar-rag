"""
OpenAI Embedder Adapter

Implements EmbedderPort using OpenAI's embedding API.
Used by QdrantRetrieverAdapter for both query embedding (retrieve)
and document chunk embedding (index).

Separated from the LLM adapter because:
- Embedding models change on a different cadence than chat models.
- Batch embedding needs its own retry/rate-limit strategy.
- The EmbedderPort can be satisfied by local models (sentence-transformers)
  without touching the LLM adapter at all.
"""

from __future__ import annotations

import logging

from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)

try:
    import openai
    from openai import AsyncOpenAI
except ImportError as exc:
    raise ImportError("openai package required for OpenAIEmbedderAdapter") from exc

# Batch size limit for OpenAI embedding API (max 2048 inputs, but keep conservative)
_BATCH_SIZE = 512


class OpenAIEmbedderAdapter:
    """
    Satisfies EmbedderPort structurally.

    Model notes:
    - text-embedding-3-small: 1536 dimensions, cheapest, good for RAG.
    - text-embedding-3-large: 3072 dimensions, higher quality, higher cost.
    - text-embedding-ada-002: legacy, 1536 dimensions.
    """

    def __init__(
        self,
        client: AsyncOpenAI,
        model: str = "text-embedding-3-small",
    ) -> None:
        self._client = client
        self._model = model

    @retry(
        retry=retry_if_exception_type(openai.RateLimitError),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        stop=stop_after_attempt(4),
        reraise=True,
    )
    async def embed(self, text: str) -> list[float]:
        """Embed a single text string. Used for query embedding at retrieve time."""
        try:
            response = await self._client.embeddings.create(
                model=self._model,
                input=text,
            )
            return response.data[0].embedding
        except openai.RateLimitError:
            raise  # tenacity handles retry
        except Exception as exc:
            raise RuntimeError(f"OpenAI embedding failed: {exc}") from exc

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """
        Embed a list of texts. Used during document indexing.
        Splits into batches to respect API limits.
        """
        if not texts:
            return []

        all_embeddings: list[list[float]] = []

        for i in range(0, len(texts), _BATCH_SIZE):
            batch = texts[i : i + _BATCH_SIZE]
            embeddings = await self._embed_batch_chunk(batch)
            all_embeddings.extend(embeddings)

        return all_embeddings

    @retry(
        retry=retry_if_exception_type(openai.RateLimitError),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        stop=stop_after_attempt(4),
        reraise=True,
    )
    async def _embed_batch_chunk(self, texts: list[str]) -> list[list[float]]:
        try:
            response = await self._client.embeddings.create(
                model=self._model,
                input=texts,
            )
            # API guarantees ordering matches input
            return [item.embedding for item in sorted(response.data, key=lambda x: x.index)]
        except openai.RateLimitError:
            raise
        except Exception as exc:
            raise RuntimeError(f"OpenAI batch embedding failed: {exc}") from exc
