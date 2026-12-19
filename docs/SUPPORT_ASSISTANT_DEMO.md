# Support Assistant Demo

This demo packages the RAG backend as a customer-support assistant for a fictional retailer, Northstar Outfitters.

## What It Demonstrates

- `support_assistant` profile selection through `ASSISTANT_PROFILE`.
- Structured answering through the profile prompt.
- Streaming disabled by profile policy.
- Feedback enabled through `/qa/feedback`.
- Sample support knowledge base ingestion through the running API.
- Browser UI connected to `/qa/answer` and `/qa/feedback`.

## Requirements

- Python 3.11.
- Project dependencies installed.
- `GEMINI_API_KEY` or `OPENAI_API_KEY` set in the shell.

The memory retrieval backend now falls back to free BM25 lexical retrieval when
OpenAI embeddings are not configured. For vector retrieval, use `qdrant` with
`EMBEDDING_PROVIDER=openai` or `EMBEDDING_PROVIDER=gemini`.

## Run

```bash
uv run --extra dev python scripts/run_support_demo.py
```

If `uv` is not installed globally but the local runner exists:

```bash
.\.uv-runner\bin\uv.exe run --extra dev python scripts/run_support_demo.py
```

The script starts:

- API: `http://127.0.0.1:8000`
- API docs: `http://127.0.0.1:8000/docs`
- Demo UI: `http://127.0.0.1:8080/support_assistant.html`

It then ingests the files in `examples/support_assistant/knowledge_base` through the running API.

## Demo Questions

- Can I exchange hiking boots for a different size?
- My package says delivered but I did not receive it. What should I do?
- What damage is covered by the one year warranty?
- How long does a password reset link last?

## Expected Behavior

- `/qa/answer` returns a grounded answer with sources and a `trace_id`.
- `/qa/stream` returns `404` because `support_assistant` disables streaming.
- `/qa/feedback` accepts ratings for returned traces.
- Online eval is not registered for this profile.

## Screenshot Capture

Start the demo, open the UI, ask a question, then capture the browser window.
Use the answer state with visible sources and trace ID for marketplace screenshots.
