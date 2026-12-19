import type { Meta, StoryObj } from "@storybook/react";
import { Feedback } from "./Feedback";

const meta: Meta<typeof Feedback> = {
  component: Feedback,
  title: "Components/Feedback",
  tags: ["autodocs"],
  parameters: {
    layout: "padded",
  },
};

export default meta;
type Story = StoryObj<typeof meta>;

export const Default: Story = {
  args: {
    traceId: "550e8400-e29b-41d4-a716-446655440000",
    onSubmitted: () => console.log("Feedback submitted"),
  },
  decorators: [
    (Story) => (
      <div className="max-w-2xl mx-auto">
        <Story />
      </div>
    ),
  ],
};

export const AfterHelpfulSelected: Story = {
  args: {
    ...Default.args,
  },
  decorators: [
    (Story) => (
      <div className="max-w-2xl mx-auto">
        <Story />
      </div>
    ),
  ],
  parameters: {
    docs: {
      description: {
        story: "Shows the feedback form after user clicks 'Helpful' button",
      },
    },
  },
};

export const AfterUnhelpfulSelected: Story = {
  args: {
    ...Default.args,
  },
  decorators: [
    (Story) => (
      <div className="max-w-2xl mx-auto">
        <Story />
      </div>
    ),
  ],
  parameters: {
    docs: {
      description: {
        story: "Shows the feedback form after user clicks 'Unhelpful' button with comment field",
      },
    },
  },
};
