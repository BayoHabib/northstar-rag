import type { Page } from "@playwright/test";

const USE_MOCK_API =
  process.env.PLAYWRIGHT_MOCK_API === "true" || process.env.CI === "true";

export async function setupMockApi(page: Page): Promise<void> {
  if (!USE_MOCK_API) {
    return;
  }

  await page.route("**/health/ready", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "ready",
        checks: {
          llm: true,
          retriever: true,
          trace_store: true,
          rate_limiter_redis: true,
        },
        profile: "knowledge_assistant",
        retrieval_backend: "qdrant",
        trace_store_backend: "postgres",
      }),
    });
  });

  await page.route("**/health/version", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        service: "rag-system",
        version: "0.1.0",
        environment: "development",
        assistant_profile: "knowledge_assistant",
        retrieval_backend: "qdrant",
        trace_store_backend: "postgres",
      }),
    });
  });

  let answerCalls = 0;

  await page.route("**/qa/answer", async (route) => {
    answerCalls += 1;

    if (answerCalls >= 3) {
      await route.fulfill({
        status: 429,
        contentType: "application/json",
        headers: {
          "Retry-After": "30",
        },
        body: JSON.stringify({ detail: "Rate limit exceeded" }),
      });
      return;
    }

    const requestBody = route.request().postDataJSON() as { question?: string } | null;
    const question = requestBody?.question || "";

    const sources = [
      {
        source_id: "returns-policy",
        relevance_score: 0.92,
        excerpt:
          "Returns are accepted within 30 days of purchase when items are in original condition.",
      },
      {
        source_id: "support-guide",
        relevance_score: 0.81,
        excerpt: `Support guidance related to: ${question || "the requested topic"}.`,
      },
    ];

    await new Promise((resolve) => setTimeout(resolve, 750));

    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        answer_text:
          "Our support policy allows returns within 30 days and encourages contacting support for help.",
        trace_id: "550e8400-e29b-41d4-a716-446655440000",
        sources,
        model_identifier: "openai/gpt-4o",
      }),
    });
  });

  await page.route("**/qa/feedback", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        trace_id: "550e8400-e29b-41d4-a716-446655440000",
        accepted: true,
      }),
    });
  });
}
