"""
Live smoke test for the Gemini LLM adapter.

Requires:
    GEMINI_API_KEY=...

Optional:
    GEMINI_MODEL=gemini-2.5-flash

This tests only the Gemini generation adapter with a tiny in-memory context.
It does not ingest documents or exercise the retrieval backend.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))


async def main() -> int:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        print("GEMINI_API_KEY is required.", file=sys.stderr)
        return 2

    from google import genai
    from domain.entities import Query, RetrievedChunk, RetrievedContext
    from domain.value_objects import RelevanceScore
    from infrastructure.llm.gemini_adapter import GeminiAdapter

    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    client = genai.Client(api_key=api_key)
    adapter = GeminiAdapter(
        client=client,
        model_name=model,
        system_prompt=(
            "Answer only from the provided context. "
            "If the answer is not present, say so."
        ),
    )

    query = Query(text="What deployment feature was added?")
    context = RetrievedContext(
        query=query,
        chunks=[
            RetrievedChunk(
                content="The RAG API now includes liveness and readiness health checks.",
                source_id="smoke-doc",
                relevance_score=RelevanceScore(0.99),
            )
        ],
    )

    answer = await adapter.generate(query, context, trace_id="gemini-smoke-test")
    print(f"model={answer.model}")
    print(f"trace_id={answer.trace_id}")
    print(f"answer={answer.text.strip()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
