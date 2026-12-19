# Deployment Readiness

This document describes the deployment controls added around the stable RAG
core. It is intended for client handoff, staging setup, and production planning.

## Runtime Configuration

Minimum local configuration:

```env
APP_ENV=development
ASSISTANT_PROFILE=knowledge_assistant
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-...
RETRIEVAL_BACKEND=memory
TRACE_STORE_BACKEND=memory
API_KEY_AUTH_ENABLED=false
```

Recommended staging or production baseline:

```env
APP_ENV=production
ASSISTANT_PROFILE=support_assistant
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-...
RETRIEVAL_BACKEND=qdrant
QDRANT_URL=https://your-qdrant-endpoint
TRACE_STORE_BACKEND=postgres
POSTGRES_DSN=postgresql://user:password@host:5432/rag
TRACE_STORE_AUTO_CREATE_SCHEMA=false
API_KEY_AUTH_ENABLED=true
API_KEY=replace-with-secret-manager-value
OTLP_ENDPOINT=http://otel-collector:4317
```

For Gemini generation, use:

```env
LLM_PROVIDER=gemini
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-2.5-flash
```

The Gemini adapter uses the official `google-genai` SDK and the same profile
prompt rendering path as the OpenAI and Anthropic adapters.

## Health Checks

Use these endpoints with Docker, Kubernetes, Render, Fly.io, ECS, or any other
runtime that supports health probes.

| Endpoint | Use |
|---|---|
| `/health/live` | Liveness probe. Confirms the process is responding. |
| `/health/ready` | Readiness probe. Checks LLM wiring, retriever wiring, and trace-store connectivity. |
| `/health/version` | Operational metadata: service, version, profile, retrieval backend, trace backend. |

Do not use `/qa/answer` as a health check. It spends LLM tokens and depends on
knowledge-base content.

## Deployment Strategies

### Single-container demo

Use this for local demonstrations and quick integration checks.

- API runs in one container.
- `RETRIEVAL_BACKEND=memory`.
- `TRACE_STORE_BACKEND=memory`.
- No external database required.
- Not restart-safe.

### Docker Compose pilot

Use this for a paid pilot where the client wants persistent traces locally or
on a small VM.

- API container.
- Qdrant container for retrieval persistence.
- Postgres container for traces and feedback.
- Redis container for workers.
- Jaeger and OpenTelemetry collector for diagnostics.

Start with:

```bash
docker-compose up -d
```

Then verify:

```bash
curl http://localhost:8000/health/ready
```

### Managed production

Use this when the product is deployed for real users.

- API on a managed container platform such as ECS Fargate, Cloud Run, Render, or Fly.io.
- Managed Postgres for trace and feedback persistence.
- Managed Qdrant Cloud or a managed vector database endpoint.
- Secret manager for `OPENAI_API_KEY`, `API_KEY`, and database credentials.
- Platform-level TLS, log routing, and autoscaling.
- Separate migration step for Postgres schema; set `TRACE_STORE_AUTO_CREATE_SCHEMA=false`.

## Production Checklist

- API-key auth enabled for non-public deployments.
- Health probes wired to `/health/live` and `/health/ready`.
- Trace persistence switched to Postgres.
- Retrieval backend switched to Qdrant or another persistent vector store.
- Secrets loaded from the platform secret manager, not committed `.env` files.
- CORS restricted for browser deployments.
- OpenTelemetry endpoint configured for trace export.
- Batch evaluation run before release.
- A seeded knowledge-base version recorded for reproducibility.

## Runtime Metrics And Alert Thresholds

The API now exposes `/metrics` for operations and demo observability.
When API-key auth is enabled, `/metrics` requires `x-api-key` like other
business endpoints.

| KPI | Warning | Critical | Operational action |
|---|---:|---:|---|
| `latency_p95_ms` | > 1200 ms for 10 min | > 2000 ms for 5 min | Check retriever latency, LLM provider latency, and request concurrency. |
| `error_rate` | > 3% for 10 min | > 8% for 5 min | Inspect 4xx vs 5xx split, then isolate auth/rate-limit from generation failures. |
| `cost_per_request_usd` | > 0.03 for 30 min | > 0.06 for 15 min | Review token growth, prompt bloat, and retrieval chunk counts. |
| `quality_rag.grounded_context_rate` | < 0.85 for 30 min | < 0.70 for 15 min | Validate ingestion freshness and retriever relevance. |

Notes:
- Use warning thresholds for investigation and traffic shaping.
- Use critical thresholds for incident declaration and rollback decision.
- Tune thresholds with production baselines after 2 to 4 weeks of stable traffic.

## Incident Triage And Rollback

### Triage order of operations

1. Confirm service status from `/health/ready` and `/health/version`.
2. Read `/metrics` and classify the incident by dominant KPI breach.
3. Split failures into auth/rate-limit (`401/403/429`) versus generation/retrieval (`5xx`, latency).
4. Verify external dependencies (LLM provider, trace store, retrieval backend).
5. Apply the smallest mitigation first: rate limiting, traffic reduction, or provider switch.

### Severity model

- `SEV-2`: warning thresholds exceeded with degraded but available service.
- `SEV-1`: critical thresholds exceeded or sustained user-facing failures.

### Rollback procedure

1. Roll back to last known good image or release tag.
2. Restart API and workers in the same deployment group.
3. Re-run readiness check: `GET /health/ready` must return `ready`.
4. Send two synthetic QA requests and one ingestion request with valid API key scope.
5. Verify `/metrics` trend returns below warning thresholds within 15 minutes.

### Post-deployment verification checklist

- Health endpoints are green (`/health/live`, `/health/ready`).
- Authentication and scoped authorization still enforce expected `401/403` behavior.
- Rate limiting still enforces `429` on configured thresholds.
- `/metrics` responds with `latency_p95_ms`, `error_rate`, `cost_per_request_usd`, and `quality_rag`.
- No new critical errors in logs during first 15 minutes.

## Known Remaining Work

- Replace API-key auth with tenant-aware auth if selling as a multi-tenant SaaS.
- Add database migrations instead of relying on automatic schema creation.
- Add a Prometheus/OpenMetrics exporter and dashboards for non-technical stakeholders.
- Add edge-level rate limiting and request-size limits at gateway/CDN level.
- Add backup and retention policy for Postgres traces.
- Add deployment manifests for the chosen hosting platform.
