import { test, expect } from "@playwright/test";
import { setupMockApi } from "./mock-api";

test.describe("Ask-Answer-Feedback Flow (Happy Path)", () => {
  test.beforeEach(async ({ page }) => {
    await setupMockApi(page);
  });

  test("E2E-01: User asks question and receives answer", async ({ page }) => {
    // Arrange: Navigate to home page
    await page.goto("/");

    // Act: Ask a question
    const askInput = page.locator("[data-testid='ask-input']");
    const askButton = page.locator("[data-testid='ask-submit']");
    const answerText = page.locator("[data-testid='answer-text']");

    await askInput.fill("What is your return policy?");
    await expect(askButton).toBeEnabled({ timeout: 5000 });
    await askButton.click();

    // Assert: Answer appears
    await expect(answerText).toBeVisible({ timeout: 10000 });
    const answerContent = await answerText.textContent();
    expect(answerContent).toBeTruthy();
    expect(answerContent).not.toContain("error");
  });

  test("E2E-02: Sources are displayed when available", async ({ page }) => {
    await page.goto("/");

    const askInput = page.locator("[data-testid='ask-input']");
    const askButton = page.locator("[data-testid='ask-submit']");
    const sourceItems = page.locator("[data-testid='answer-source-item']");

    await askInput.fill("Tell me about shipping");
    await expect(askButton).toBeEnabled({ timeout: 5000 });
    await askButton.click();

    // Sources should appear after answer loads
    await expect(sourceItems.first()).toBeVisible({ timeout: 10000 });
    const sourceCount = await sourceItems.count();
    expect(sourceCount).toBeGreaterThan(0);
  });

  test("E2E-03: Trace ID is visible in answer", async ({ page }) => {
    await page.goto("/");

    const askInput = page.locator("[data-testid='ask-input']");
    const askButton = page.locator("[data-testid='ask-submit']");
    const traceId = page.locator("[data-testid='answer-trace-id']");

    await askInput.fill("What about warranties?");
    await expect(askButton).toBeEnabled({ timeout: 5000 });
    await askButton.click();

    await expect(traceId).toBeVisible({ timeout: 10000 });
    const traceText = await traceId.textContent();
    expect(traceText).toMatch(/Trace ID:/);
  });
});

test.describe("Feedback Submission", () => {
  test.beforeEach(async ({ page }) => {
    await setupMockApi(page);
  });

  test("E2E-04: User can submit helpful feedback", async ({ page }) => {
    await page.goto("/");

    const askInput = page.locator("[data-testid='ask-input']");
    const askButton = page.locator("[data-testid='ask-submit']");
    const feedbackHelpful = page.locator("[data-testid='feedback-helpful']");
    const feedbackSubmit = page.locator("[data-testid='feedback-submit']");

    await askInput.fill("Question?");
    await expect(askButton).toBeEnabled({ timeout: 5000 });
    await askButton.click();

    // Wait for answer and feedback buttons
    await expect(feedbackHelpful).toBeVisible({ timeout: 10000 });

    // Click helpful
    await feedbackHelpful.click();

    // Click submit
    await expect(feedbackSubmit).toBeVisible();
    await feedbackSubmit.click();

    // Success message should appear
    const successMsg = page.locator("text=Thank you for your feedback");
    await expect(successMsg).toBeVisible({ timeout: 5000 });
  });

  test("E2E-05: User can submit unhelpful feedback with comment", async ({ page }) => {
    await page.goto("/");

    const askInput = page.locator("[data-testid='ask-input']");
    const askButton = page.locator("[data-testid='ask-submit']");
    const feedbackUnhelpful = page.locator("[data-testid='feedback-unhelpful']");
    const feedbackComment = page.locator("[data-testid='feedback-comment']");
    const feedbackSubmit = page.locator("[data-testid='feedback-submit']");

    await askInput.fill("Something?");
    await expect(askButton).toBeEnabled({ timeout: 5000 });
    await askButton.click();

    await expect(feedbackUnhelpful).toBeVisible({ timeout: 10000 });
    await feedbackUnhelpful.click();

    await expect(feedbackComment).toBeVisible();
    await feedbackComment.fill("Not specific enough");
    await feedbackSubmit.click();

    const successMsg = page.locator("text=Thank you for your feedback");
    await expect(successMsg).toBeVisible({ timeout: 5000 });
  });
});

test.describe("Error States", () => {
  test.beforeEach(async ({ page }) => {
    await setupMockApi(page);
  });

  test("E2E-06: Rate limit error is displayed", async ({ page }) => {
    await page.goto("/");

    const askInput = page.locator("[data-testid='ask-input']");
    const askButton = page.locator("[data-testid='ask-submit']");

    // Simulate multiple rapid requests to trigger rate limit
    for (let i = 0; i < 3; i++) {
      await askInput.fill(`Question ${i}`);
      await expect(askButton).toBeEnabled({ timeout: 5000 });
      await askButton.click();
      await page.waitForTimeout(500);
    }

    // Rate limit error message should appear
    const errorMsg = page.locator("text=Too many requests");
    await expect(errorMsg).toBeVisible({ timeout: 5000 });
  });

  test("E2E-07: General error recovery", async ({ page }) => {
    await page.goto("/");

    const askInput = page.locator("[data-testid='ask-input']");
    const askButton = page.locator("[data-testid='ask-submit']");

    // Try to ask with empty input (should be disabled)
    expect(await askButton.isDisabled()).toBe(true);

    // Fill input and submit
    await askInput.fill("Valid question");
    await expect(askButton).toBeEnabled({ timeout: 5000 });
    await askButton.click();

    // Wait for response or error
    await expect(page.locator("[data-testid='answer-text']")).toBeVisible({ timeout: 10000 });
  });
});
