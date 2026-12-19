"""
Prometheus custom metrics for the RAG system.

This module defines application-level business metrics as singletons.
It is imported once at app startup (via main.py) so counters/histograms
are shared across all requests within the same process.

For multi-instance deployments, each replica exposes its own /metrics/prometheus
endpoint; Prometheus scrapes and aggregates them.

Metrics exposed:
    rag_answers_total           — RAG answers generated, by provider/profile/status/tenant
    rag_answer_duration_seconds — End-to-end RAG answer latency histogram
    rag_rate_limit_hits_total   — HTTP 429 rejections, by scope/tenant
    rag_ingestion_total         — Documents ingested, by status
"""

from __future__ import annotations

from prometheus_client import Counter, Histogram

# ---------------------------------------------------------------------------
# Q&A metrics
# ---------------------------------------------------------------------------

RAG_ANSWERS_TOTAL = Counter(
    "rag_answers_total",
    "Total RAG answers generated",
    ["provider", "profile", "status", "tenant"],  # tenant: tenant-id | none
)

RAG_ANSWER_DURATION = Histogram(
    "rag_answer_duration_seconds",
    "End-to-end RAG answer latency in seconds",
    buckets=[0.1, 0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0, 30.0],
)

# ---------------------------------------------------------------------------
# Rate limiting metrics
# ---------------------------------------------------------------------------

RAG_RATE_LIMIT_HITS_TOTAL = Counter(
    "rag_rate_limit_hits_total",
    "Total requests rejected by the rate limiter (HTTP 429)",
    ["scope", "tenant"],
)

# ---------------------------------------------------------------------------
# Cost metrics
# ---------------------------------------------------------------------------

RAG_COST_USD_TOTAL = Counter(
    "rag_cost_usd_total",
    "Cumulative estimated LLM cost in USD since process start",
    [],
)

# ---------------------------------------------------------------------------
# Ingestion metrics
# ---------------------------------------------------------------------------

RAG_INGESTION_TOTAL = Counter(
    "rag_ingestion_total",
    "Total document ingestion jobs, by status",
    ["status"],  # status: success | error | skipped
)
