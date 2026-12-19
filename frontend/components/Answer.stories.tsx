import type { Meta, StoryObj } from "@storybook/react";
import { Answer } from "./Answer";

const meta: Meta<typeof Answer> = {
  component: Answer,
  title: "Components/Answer",
  tags: ["autodocs"],
  parameters: {
    layout: "padded",
  },
};

export default meta;
type Story = StoryObj<typeof meta>;

export const Default: Story = {
  args: {
    answer:
      "Our return policy allows returns within 30 days of purchase. Items must be in original condition with all packaging intact. For more information, please contact our support team.",
    sources: [
      {
        sourceId: "returns-policy",
        relevanceScore: 0.92,
        excerpt:
          "Returns are accepted within 30 days of purchase when items are in original condition.",
      },
      {
        sourceId: "customer-service-guide",
        relevanceScore: 0.81,
        excerpt: "Contact support for additional help with returns and exchanges.",
      },
    ],
    traceId: "550e8400-e29b-41d4-a716-446655440000",
    modelIdentifier: "openai/gpt-4o",
  },
  decorators: [
    (Story) => (
      <div className="max-w-2xl mx-auto">
        <Story />
      </div>
    ),
  ],
};

export const MultipleSourcesDetailed: Story = {
  args: {
    answer:
      "We offer free shipping on orders over $50 to most continental US locations. Expedited shipping options are available for an additional fee. Processing typically takes 1-2 business days.",
    sources: [
      {
        sourceId: "shipping-standard",
        relevanceScore: 0.95,
        excerpt: "Free shipping applies to most continental US locations on orders over $50.",
      },
      {
        sourceId: "shipping-expedited",
        relevanceScore: 0.88,
        excerpt: "Expedited shipping is available for an additional fee.",
      },
      {
        sourceId: "processing-timeline",
        relevanceScore: 0.77,
        excerpt: "Processing usually takes 1 to 2 business days.",
      },
    ],
    traceId: "550e8400-e29b-41d4-a716-446655440001",
    modelIdentifier: "openai/gpt-4o",
  },
  decorators: [
    (Story) => (
      <div className="max-w-2xl mx-auto">
        <Story />
      </div>
    ),
  ],
};

export const NoSources: Story = {
  args: {
    answer: "This is a general knowledge answer without specific sources.",
    sources: [],
    traceId: "550e8400-e29b-41d4-a716-446655440002",
    modelIdentifier: "openai/gpt-4o",
  },
  decorators: [
    (Story) => (
      <div className="max-w-2xl mx-auto">
        <Story />
      </div>
    ),
  ],
};

export const LongAnswer: Story = {
  args: {
    answer:
      "Our product warranty covers manufacturing defects for one year from the date of purchase. This includes failures due to normal use and workmanship. However, the warranty does not cover damage from accidents, misuse, or normal wear and tear. If your product fails within the warranty period, we will either repair or replace it at no cost. To file a warranty claim, please contact our support team with proof of purchase and details about the issue. Most claims are processed within 5-7 business days. For products purchased from authorized retailers, warranty terms remain the same. Extended warranty options are available for an additional fee and can be purchased at the time of initial purchase or within 30 days afterwards.",
    sources: [
      {
        sourceId: "warranty-coverage",
        relevanceScore: 0.93,
        excerpt: "Warranty covers manufacturing defects for one year from purchase.",
      },
      {
        sourceId: "warranty-claims",
        relevanceScore: 0.84,
        excerpt: "Warranty claims require proof of purchase and a description of the issue.",
      },
      {
        sourceId: "extended-warranty",
        relevanceScore: 0.7,
        excerpt: "Extended warranty options can be purchased within 30 days.",
      },
      {
        sourceId: "authorized-retailers",
        relevanceScore: 0.66,
        excerpt: "Products purchased from authorized retailers keep the same warranty terms.",
      },
    ],
    traceId: "550e8400-e29b-41d4-a716-446655440003",
    modelIdentifier: "openai/gpt-4o",
  },
  decorators: [
    (Story) => (
      <div className="max-w-2xl mx-auto">
        <Story />
      </div>
    ),
  ],
};
