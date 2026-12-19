import type { Decorator, Meta, StoryObj } from "@storybook/react";
import { Ask } from "./Ask";

const meta: Meta<typeof Ask> = {
  component: Ask,
  title: "Components/Ask",
  tags: ["autodocs"],
  parameters: {
    layout: "padded",
  },
};

export default meta;
type Story = StoryObj<typeof meta>;

const commonArgs = {
  question: "",
  onQuestionChange: (value: string) => console.log("Question:", value),
  onSubmitQuestion: () => console.log("Submit question"),
  onQuickPromptSelect: (prompt: string) => console.log("Prompt:", prompt),
  onRetry: () => console.log("Retry"),
  apiStatusLabel: "Backend localhost:8000",
};

const centeredDecorator: Decorator[] = [
  (Story) => (
    <div className="mx-auto max-w-4xl">
      <Story />
    </div>
  ),
];

export const Default: Story = {
  args: {
    ...commonArgs,
    state: "empty",
  },
  decorators: centeredDecorator,
};

export const Loading: Story = {
  args: {
    ...commonArgs,
    question: "What is your return policy?",
    state: "loading",
    isSubmitting: true,
  },
  decorators: centeredDecorator,
};

export const RateLimited: Story = {
  args: {
    ...commonArgs,
    question: "What is your return policy?",
    state: "rate-limited",
    errorMessage: "Rate limit exceeded",
    retryAfterSeconds: 30,
  },
  decorators: centeredDecorator,
};
