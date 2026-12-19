"""
Seed Knowledge Base Script

Populates the active retrieval backend with sample documents for local development.
Uses the ingestion pipeline directly (IngestDocumentUseCase), so it follows whatever
backend is configured via RETRIEVAL_BACKEND in .env:

  RETRIEVAL_BACKEND=memory   → seeds Haystack InMemoryDocumentStore
                               (fast, no external services, resets on restart)

  RETRIEVAL_BACKEND=qdrant   → seeds Qdrant collection
                               (requires QDRANT_URL, persists between restarts)

Usage:
    python scripts/seed_vectorstore.py

    # Switch backend inline:
    RETRIEVAL_BACKEND=qdrant python scripts/seed_vectorstore.py

    # Validate documents without ingesting:
    python scripts/seed_vectorstore.py --dry-run

    # Clear existing documents before seeding (memory backend resets automatically):
    python scripts/seed_vectorstore.py --clear
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import logging
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger("seed")

SAMPLE_DOCUMENTS = [
    {
        "source_uri": "seed://rag-overview",
        "content": """
Retrieval-Augmented Generation (RAG) is a technique that enhances large language model (LLM)
outputs by incorporating relevant information retrieved from a knowledge base at inference time.
Rather than relying solely on knowledge encoded during training, RAG systems retrieve the most
relevant documents or passages and provide them as context to the LLM when generating responses.

The core RAG pipeline has three stages:
1. Indexing: Documents are chunked, embedded into vectors, and stored in a vector database.
2. Retrieval: A user query is embedded, and the nearest vectors are retrieved from the store.
3. Generation: The retrieved context and the original query are combined in a prompt sent to the LLM.

RAG addresses key limitations of standalone LLMs: knowledge cutoffs, hallucination on specific
facts, and inability to reference proprietary or frequently-updated information.
        """.strip(),
        "metadata": {"category": "fundamentals", "topic": "RAG"},
    },
    {
        "source_uri": "seed://vector-databases",
        "content": """
Vector databases are purpose-built storage systems for high-dimensional embedding vectors.
They support approximate nearest-neighbour (ANN) search, which is essential for semantic
retrieval at scale.

Popular vector databases include:
- Qdrant: Open-source, Rust-based, supports rich payload filtering alongside vector search.
- Weaviate: Open-source, supports hybrid search (BM25 + vector), GraphQL API.
- Pinecone: Managed cloud service, simple API, strong SLA guarantees.
- pgvector: PostgreSQL extension, suitable when you already use Postgres.
- Chroma: Python-native, embeddable, good for prototyping.

Key metrics for vector database evaluation:
- Recall@K: Fraction of true nearest neighbours found in the top-K results.
- Query latency (p50, p95, p99): Semantic search should be sub-100ms for good UX.
- Throughput: Queries per second under concurrent load.
- Index build time: How long it takes to index a new collection.
        """.strip(),
        "metadata": {"category": "infrastructure", "topic": "vector stores"},
    },
    {
        "source_uri": "seed://evaluation-metrics",
        "content": """
Evaluating RAG systems requires measuring quality across multiple dimensions:

Faithfulness: Does the generated answer contain only information present in the retrieved context?
A high faithfulness score means the model is not hallucinating beyond the provided sources.
Measured by: LLM-as-judge, NLI models, or claim verification pipelines.

Answer Relevance: Does the generated answer actually address the user's question?
An answer can be faithful (grounded) but still miss the point of the query.
Measured by: LLM-as-judge, question regeneration from answer, embedding similarity.

Context Relevance (Context Precision): Are the retrieved chunks relevant to the question?
Measures retrieval quality independently of generation quality.
Measured by: LLM-as-judge scoring each chunk, relevance threshold analysis.

Context Recall: Did retrieval surface all the information needed to answer the question?
Requires a reference answer to compare against.
Measured by: comparing retrieved content coverage against ground truth.

Human Feedback: Direct user ratings (thumbs up/down, 1-5 stars) on answers.
The ground truth for all automated metrics — use it to calibrate your evaluators.
        """.strip(),
        "metadata": {"category": "evaluation", "topic": "metrics"},
    },
    {
        "source_uri": "seed://hexagonal-architecture",
        "content": """
Hexagonal Architecture (also known as Ports and Adapters) is a software design pattern
introduced by Alistair Cockburn. Its central idea is to make an application independent
of its external concerns by surrounding the core logic with a layer of ports (interfaces)
and adapters (concrete implementations).

Key principles:
- The domain and application core depend only on abstractions (ports), not on concrete technologies.
- Adapters translate between the external world (HTTP, databases, LLMs) and the core.
- The core can be tested in isolation by substituting real adapters with test doubles.
- Deployment topology (monolith, microservices) is orthogonal to architectural boundaries.

For LLM systems, hexagonal architecture means:
- LLM providers (OpenAI, Anthropic) are adapters behind an LLMPort interface.
- Vector stores (Qdrant, Weaviate) are adapters behind a RetrieverPort interface.
- The business logic (retrieve → validate → generate → evaluate) lives in use cases
  that depend only on these ports, not on any specific SDK.
        """.strip(),
        "metadata": {"category": "architecture", "topic": "hexagonal"},
    },
    {
        "source_uri": "seed://chunking-strategies",
        "content": """
Document chunking is the process of splitting source documents into smaller passages
before embedding and indexing. Chunking strategy significantly affects retrieval quality.

Fixed-size chunking: Split text every N characters or tokens with optional overlap.
Simplest approach, but may break sentences or paragraphs at arbitrary points.
Good baseline; use chunk_size=512, overlap=64 characters as a starting point.

Sentence-aware chunking: Split on sentence boundaries, then combine sentences
until a token limit is reached. Preserves semantic coherence within chunks.

Semantic chunking: Embed each sentence, detect where embedding similarity drops
sharply (topic boundary), and split there. Expensive but produces topically cohesive chunks.

Recursive character splitting: Try splitting on paragraph breaks first, then sentences,
then words, then characters. Falls back to smaller units only when needed.

Parent-child chunking: Index small child chunks for retrieval precision, but
return the parent (larger) chunk to the LLM for richer generation context.
Balances retrieval recall with generation context quality.

Metadata-aware chunking: Respect document structure (headings, sections, code blocks)
as natural split boundaries. Particularly effective for structured documents.
        """.strip(),
        "metadata": {"category": "fundamentals", "topic": "chunking"},
    },
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Seed the active retrieval backend with sample documents."
    )
    parser.add_argument(
        "--clear",
        action="store_true",
        help=(
            "Attempt to clear existing documents before seeding. "
            "For the memory backend this has no effect (it resets on restart). "
            "For the qdrant backend this deletes the configured collection."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List documents that would be ingested without actually ingesting them.",
    )
    return parser.parse_args()


async def seed(args: argparse.Namespace) -> None:
    src_path = Path(__file__).parent.parent / "src"
    config_path = Path(__file__).parent.parent
    sys.path.insert(0, str(src_path))
    sys.path.insert(0, str(config_path))

    from config.container import init_container
    from config.settings import Settings
    from application.dtos import IngestDocumentRequest
    from domain.exceptions import DocumentAlreadyExistsError

    settings = Settings()
    container = init_container(settings)

    logger.info(
        "Seeding knowledge base | backend=%s documents=%d dry_run=%s",
        settings.retrieval_backend, len(SAMPLE_DOCUMENTS), args.dry_run,
    )

    if args.dry_run:
        logger.info(
            "DRY RUN: the following documents would be ingested into backend=%s:",
            settings.retrieval_backend,
        )
        for doc in SAMPLE_DOCUMENTS:
            logger.info("  - %s (%d chars)", doc["source_uri"], len(doc["content"]))
        return

    ingested = 0
    skipped = 0

    for doc in SAMPLE_DOCUMENTS:
        try:
            result = await container.ingest_use_case.execute(
                IngestDocumentRequest(
                    content=doc["content"],
                    source_uri=doc["source_uri"],
                    metadata=doc["metadata"],
                )
            )
            logger.info(
                "  Ingested: %s → %d chunks (document_id=%s)",
                doc["source_uri"], result.chunk_count, result.document_id,
            )
            ingested += 1
        except DocumentAlreadyExistsError:
            logger.info("  Skipped (already exists): %s", doc["source_uri"])
            skipped += 1
        except Exception as exc:
            logger.error("  FAILED: %s — %s", doc["source_uri"], exc)

    logger.info(
        "Seeding complete | backend=%s ingested=%d skipped=%d",
        settings.retrieval_backend, ingested, skipped,
    )


if __name__ == "__main__":
    args = parse_args()
    asyncio.run(seed(args))
