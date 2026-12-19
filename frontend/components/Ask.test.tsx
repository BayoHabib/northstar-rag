import { render, screen, fireEvent } from "@testing-library/react";
import { Ask } from "@/components/Ask";
import { describe, it, expect, vi, beforeEach } from "vitest";
import type { ComponentProps } from "react";

describe("Ask Component", () => {
  let mockOnQuestionChange: ReturnType<typeof vi.fn>;
  let mockOnSubmitQuestion: ReturnType<typeof vi.fn>;
  let mockOnQuickPromptSelect: ReturnType<typeof vi.fn>;
  let mockOnRetry: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    mockOnQuestionChange = vi.fn();
    mockOnSubmitQuestion = vi.fn();
    mockOnQuickPromptSelect = vi.fn();
    mockOnRetry = vi.fn();
  });

  const renderAsk = (overrides?: Partial<ComponentProps<typeof Ask>>) =>
    render(
      <Ask
        question=""
        onQuestionChange={mockOnQuestionChange}
        onSubmitQuestion={mockOnSubmitQuestion}
        onQuickPromptSelect={mockOnQuickPromptSelect}
        onRetry={mockOnRetry}
        state="empty"
        apiStatusLabel="Backend localhost:8000"
        {...overrides}
      />
    );

  it("renders the main composer and empty state", () => {
    renderAsk();

    expect(screen.getByText("Ask a question")).toBeInTheDocument();
    const input = screen.getByTestId("ask-input");
    const button = screen.getByTestId("ask-submit");
    const emptyState = screen.getByTestId("state-empty");

    expect(input).toBeInTheDocument();
    expect(button).toBeInTheDocument();
    expect(emptyState).toBeInTheDocument();
  });

  it("disables submit button when input is empty", () => {
    renderAsk();

    const button = screen.getByTestId("ask-submit");
    expect(button).toBeDisabled();
  });

  it("enables submit button when input has text", async () => {
    const { rerender } = renderAsk();

    const input = screen.getByTestId("ask-input");
    const button = screen.getByTestId("ask-submit");

    fireEvent.change(input, { target: { value: "Test question" } });

    expect(mockOnQuestionChange).toHaveBeenCalledWith("Test question");

    rerender(
      <Ask
        question="Test question"
        onQuestionChange={mockOnQuestionChange}
        onSubmitQuestion={mockOnSubmitQuestion}
        onQuickPromptSelect={mockOnQuickPromptSelect}
        onRetry={mockOnRetry}
        state="empty"
        apiStatusLabel="Backend localhost:8000"
      />
    );

    expect(button).not.toBeDisabled();
  });

  it("shows quick prompts and calls the selection handler", () => {
    renderAsk();

    const quickPrompts = screen.getAllByTestId("quick-prompt");
    expect(quickPrompts).toHaveLength(3);

    fireEvent.click(quickPrompts[0]);
    expect(mockOnQuickPromptSelect).toHaveBeenCalledWith("What is your return policy?");
  });

  it("shows loading and retry states", () => {
    renderAsk({
      state: "rate-limited",
      errorMessage: "Rate limit exceeded",
      retryAfterSeconds: 30,
      question: "What is your return policy?",
      onRetry: mockOnRetry,
    });

    expect(screen.getByTestId("state-rate-limited")).toBeInTheDocument();
    expect(screen.getByText(/Try again in 30 seconds/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Retry now/i }));
    expect(mockOnRetry).toHaveBeenCalled();
  });
});
