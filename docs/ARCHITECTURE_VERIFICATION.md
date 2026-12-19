# Architecture Verification

## Import Boundaries

```bash
uv run --extra dev lint-imports
```

Expected contracts:

- Domain must not import frameworks.
- Application must not import frameworks.
- Domain must not import application or infrastructure.
- Application must not import infrastructure or API.

## Behavioral Tests

```bash
uv run --extra dev python -m pytest -q
uv run --extra dev python -m pytest -q tests/unit
uv run --extra dev python -m pytest -q tests/integration
```

## Profile Smoke Checks

For `knowledge_assistant`:

- Streaming enabled.
- Feedback enabled.
- Online eval handler registered.
- Structured answering disabled.

For `support_assistant`:

- Streaming disabled.
- Feedback enabled.
- Online eval handler not registered.
- Structured answering enabled.
- `/qa/stream` returns `404`.

## Packaging Smoke

```bash
uv pip install --target .packaging-smoke --no-deps -e .
```

## Deployment Smoke Checks

With the API running:

```bash
curl http://localhost:8000/health/live
curl http://localhost:8000/health/ready
curl http://localhost:8000/health/version
```

If API-key auth is enabled, `/qa/*`, `/ingestion/*`, `/evaluation/*`, and
`/metrics` requests must include `x-api-key`. Health and OpenAPI endpoints
remain unauthenticated for platform probes.

## Manual Demo Acceptance

- Run `scripts/run_support_demo.py`.
- Ask at least three support questions.
- Confirm sources are returned.
- Submit feedback for one trace.
- Confirm `/qa/stream` is unavailable for the support profile.
