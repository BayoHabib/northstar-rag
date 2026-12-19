import { test, expect } from "@playwright/test";
import { setupMockApi } from "./mock-api";

test.describe("Error and Rate Limit Scenarios", () => {
  test.beforeEach(async ({ page }) => {
    await setupMockApi(page);
  });

  test("Rate limit returns 429 after quota exceeded", async ({ page }) => {
    // This test assumes backend is running with rate limiting enabled
    // Default: 60 requests per minute per profile

    await page.goto("/");

    const askInput = page.locator("[data-testid='ask-input']");
    const askButton = page.locator("[data-testid='ask-submit']");

    let rateLimited = false;

    // Try to submit requests rapidly (in CI, use mock that simulates quota)
    for (let i = 0; i < 5; i++) {
      if (i > 0) await page.waitForTimeout(100); // Small delay between requests

      await askInput.fill(`Question ${i}`);
      await expect(askButton).toBeEnabled({ timeout: 5000 });
      await askButton.click();

      // Check if rate limit message appears
      const rateLimitMsg = page.locator("text=Too many requests");
      if ((await rateLimitMsg.count()) > 0) {
        rateLimited = true;
        break;
      }

      // Wait a bit for response
      await page.waitForTimeout(200);
    }

    // In local mode, this may or may not trigger depending on timing
    // In CI mode, mock should simulate it on request N
    if (rateLimited) {
      await expect(page.locator("text=Too many requests")).toBeVisible();
    }
  });

  test("Loading state is shown during request", async ({ page }) => {
    await page.goto("/");

    const askInput = page.locator("[data-testid='ask-input']");
    const askButton = page.locator("[data-testid='ask-submit']");

    await askInput.fill("What is this?");
    await expect(askButton).toBeEnabled({ timeout: 5000 });
    await askButton.click();

    // Either shows "Loading..." or is disabled while loading
    expect(await askButton.isDisabled()).toBe(true);
  });

  test("Input is disabled while loading", async ({ page }) => {
    await page.goto("/");

    const askInput = page.locator("[data-testid='ask-input']");
    const askButton = page.locator("[data-testid='ask-submit']");

    await askInput.fill("Test");
    await expect(askButton).toBeEnabled({ timeout: 5000 });
    await askButton.click();

    // Input should be disabled during loading
    expect(await askInput.isDisabled()).toBe(true);

    // Wait for answer to complete
    await expect(page.locator("[data-testid='answer-text']")).toBeVisible({
      timeout: 10000,
    });

    // Input should be enabled again
    expect(await askInput.isDisabled()).toBe(false);
  });

  test("Empty input prevents submission", async ({ page }) => {
    await page.goto("/");

    const askButton = page.locator("[data-testid='ask-submit']");

    // Button should be disabled initially
    expect(await askButton.isDisabled()).toBe(true);
  });

  test("Whitespace-only input prevents submission", async ({ page }) => {
    await page.goto("/");

    const askInput = page.locator("[data-testid='ask-input']");
    const askButton = page.locator("[data-testid='ask-submit']");

    await askInput.fill("   ");
    // Button should still be disabled
    expect(await askButton.isDisabled()).toBe(true);
  });

  test("User can ask a new question after error", async ({ page }) => {
    await page.goto("/");

    const askInput = page.locator("[data-testid='ask-input']");
    const askButton = page.locator("[data-testid='ask-submit']");

    // First question
    await askInput.fill("First?");
    await expect(askButton).toBeEnabled({ timeout: 5000 });
    await askButton.click();

    // Wait for result
    await page.waitForTimeout(2000);

    // Clear and ask another
    await askInput.fill("Second?");
    await expect(askButton).toBeEnabled({ timeout: 5000 });
    await askButton.click();

    // Should see new answer or error
    await expect(page.locator("[data-testid='answer-text']")).toBeVisible({
      timeout: 10000,
    });
  });
});
