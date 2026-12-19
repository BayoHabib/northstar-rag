# Northstar RAG

**A support assistant that shows the policy behind each answer.**

A customer wants to return hiking boots after two weeks. The agent needs to check both the return window and the packaging rules. Northstar searches the retailer's policies, presents the relevant passages alongside a suggested reply, and connects the agent's feedback to the answer through a trace ID.

[Run locally](#run-locally) · [Architecture](#architecture) · [Sample policies](examples/support_assistant/knowledge_base) · [Tests](#tests)

![Northstar answer with the return window, footwear packaging rules and two source excerpts](docs/images/answer.png)

*Playwright screenshot with a simulated API response based on the [returns policy](examples/support_assistant/knowledge_base/returns-and-exchanges.md). Scores are illustrative. In a live response, relevance measures the retrieval match, not the probability that the answer is correct.*

## Architecture

```mermaid
flowchart TD
    UI["Next.js support workspace"] --> API["FastAPI · key scopes and rate limits"]
    API -->|Document| I["Chunk and embed"]
    I --> V[("Qdrant")]
    API -->|Question| R["Retrieve passages"]
    V --> R
    R --> G{"Enough relevant context?"}
    G -->|No| X["HTTP 422 · no generation"]
    G -->|Yes| L["Generate with the retrieved passages"]
    L --> T[("PostgreSQL · answer traces")]
    T --> A["Answer · excerpts · trace ID"]
    API -->|Feedback by trace ID| T
```

The diagram shows the Docker configuration. The [answer use case](src/application/answer_question.py) checks the retrieval policy before calling a model. [Domain ports](src/domain/ports) separate the use cases from storage and model SDKs. [The container](config/container.py) selects adapters at startup.

| Capability | Implementation |
| --- | --- |
| Generation | OpenAI, Gemini or Anthropic adapters |
| Retrieval | Qdrant with OpenAI or Gemini embeddings, or an in-memory Haystack index |
| Evaluation | [Golden dataset](tests/eval/datasets/golden-v1.json), batch scoring and optional online evaluation |
| Operations | Redis rate limiting, Prometheus metrics, Grafana dashboards and OpenTelemetry tracing |

## Run locally

Use Docker Compose, Node.js 20+ and npm. The following setup uses OpenAI for generation and embeddings. Live requests can incur provider charges.

```sh
git clone https://github.com/BayoHabib/northstar-rag.git
cd northstar-rag
```

Create a local `.env` in the repository root. Replace both placeholders with distinct values.

```dotenv
API_KEY=replace-with-a-random-local-secret
LLM_PROVIDER=openai
OPENAI_API_KEY=replace-with-your-provider-key
EMBEDDING_PROVIDER=openai
RETRIEVAL_BACKEND=qdrant
TRACE_STORE_BACKEND=postgres
RATE_LIMITER_BACKEND=redis
ASSISTANT_PROFILE=support_assistant
```

```sh
docker compose up -d --build
curl http://localhost:8000/health/ready
cd frontend
npm ci
npm run dev
```

Wait for [API readiness](http://localhost:8000/health/ready) to report `ready`. Open the [workspace](http://localhost:3001) and select **Show advanced**. Set the API base to `http://localhost:8000` and enter the local `API_KEY`. Keep provider credentials on the server.

1. Open [ingestion](http://localhost:3001/ingestion) and choose `examples/support_assistant/knowledge_base/returns-and-exchanges.md`.
2. Review the extracted text and click **Ingest document**.
3. Return to **Ask** and try *Can I return unused hiking boots after two weeks? How do I pack them?*
4. Compare the answer with the source excerpts and submit feedback.

<details>
<summary>Preview the document import form</summary>

![Markdown file imported in the Next.js form before submission](docs/images/ingestion.png)

*Browser preview of a sample file with simulated health checks. No document was submitted for this screenshot.*

</details>

**Run guided demo** writes three additional sample documents to the configured backend and asks a returns question. Use a separate demo index for this workflow.

## API and operations

Explore the [local API docs](http://localhost:8000/docs) during development. Protected routes expect the `x-api-key` header.

| Route | Purpose |
| --- | --- |
| `POST /ingestion/documents` | Index text with a source URI and metadata |
| `POST /ingestion/retrieve-debug` | Inspect passages before generation |
| `POST /qa/answer` | Return an answer, excerpts, model and trace ID |
| `POST /qa/feedback` | Rate an answer from 1 to 5 |
| `POST /evaluation/batch` | Evaluate a dataset with a configured judge |
| `GET /metrics` | Inspect runtime indicators |

The full stack exposes [Grafana](http://localhost:3000), [Prometheus](http://localhost:9090) and [Jaeger](http://localhost:16686). See the [Compose file](docker-compose.yml) for ports and services.

## Tests

Run backend tests from the repository root with Python 3.11 and uv.

```sh
uv run --extra dev python -m pytest -q tests/unit tests/integration
```

Run frontend checks from `frontend/` after installing dependencies. The browser tests below use mocked API responses.

```sh
npm run type-check
npm run lint
npx playwright install chromium
PLAYWRIGHT_MOCK_API=true npm run test:e2e -- --project=chromium
```

## Deployment boundaries

- The ingestion API accepts text. Extract text from PDF and DOCX files before uploading.
- Tenant and project checks do not isolate retrieval across customers. Use separate indexes and deployments for independent datasets.
- The demo UI stores settings and recent answers in browser storage. Use disposable credentials and fictional data on a trusted local machine.
- Keep the Compose stack on a trusted development network. Review exposed ports, dashboard access, credentials and trace retention before deployment.
