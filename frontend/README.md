# RAG Support Assistant UI

Next.js 14 + React 18 + TypeScript + Tailwind CSS

## Quick Start

### Prerequisites
- Node.js 18+ 
- npm or yarn

### Installation

```bash
cd frontend
npm install
```

### Development

```bash
npm run dev
```

Open [http://localhost:3001](http://localhost:3001) to see the app.

### Build & Deploy

```bash
npm run build
npm start
```

## Environment Variables

Create `.env.local`:

```env
NEXT_PUBLIC_API_URL=http://localhost:8000
# Optional:
# NEXT_PUBLIC_API_KEY=your-api-key-here
# NEXT_PUBLIC_TENANT_ID=your-tenant-id
# NEXT_PUBLIC_PROJECT_ID=your-project-id
```

For production, set to your backend API URL.

## Project Structure

```
frontend/
├── app/
│   ├── layout.tsx         # Root layout with QueryClient
│   ├── page.tsx           # Main Ask-Answer-Feedback flow
│   └── globals.css        # Global styles + tokens import
├── components/
│   ├── Ask.tsx            # Question input component
│   ├── Answer.tsx         # Answer display component
│   ├── Feedback.tsx       # Feedback submission component
│   └── index.ts
├── lib/
│   ├── api.ts             # Backend API client
│   └── tokens.ts          # Design token exports
├── styles/
│   └── tokens.css         # CSS variables (design tokens)
├── e2e/
│   ├── ask-answer-feedback.spec.ts
│   └── error-and-rate-limit.spec.ts
├── package.json
├── tsconfig.json
├── next.config.js
├── tailwind.config.ts
├── postcss.config.js
├── vitest.config.ts
├── vitest.setup.ts
├── playwright.config.ts
└── README.md
```

## Scripts

### Development
- `npm run dev` - Start dev server (port 3001)
- `npm run build` - Build production bundle
- `npm start` - Start production server

### Quality & Testing
- `npm run lint` - Run ESLint
- `npm run format` - Format code with Prettier
- `npm run type-check` - Run TypeScript type checker
- `npm test` - Run unit tests (Vitest)
- `npm run test:watch` - Watch mode for unit tests
- `npm run test:e2e` - Run E2E tests (Playwright)
- `npm run test:e2e:ui` - E2E tests with UI
- `npm run storybook` - Start Storybook (port 6006)
- `npm run build-storybook` - Build static Storybook

## Design System

See [TOKENS_README.md](./TOKENS_README.md) for token usage patterns, CSS variables, typography scales, and color system.

### Token Files
- `styles/tokens.css` - CSS variables (colors, typography, spacing, etc.)
- `lib/tokens.ts` - TypeScript export of token values
- `tailwind.config.ts` - Tailwind config extending tokens

## API Integration

Backend endpoints used:

### POST /qa/answer
```typescript
Request:
{
  question: string
}

Response:
{
  answer_text: string
  sources: Array<{ source_id: string; relevance_score: number; excerpt: string }>
  trace_id: string
  model_identifier: string
}
```

### POST /qa/feedback
```typescript
Request:
{
  trace_id: string
  rating: number
  comment?: string
  reviewer_id?: string
  tenant_id?: string
}

Response:
{
  trace_id: string
  accepted: boolean
}
```

### POST /ingestion/documents
```typescript
Request:
{
  content: string
  source_uri: string
  metadata?: Record<string, unknown>
}

Response:
{
  document_id: string
  source_uri: string
  chunk_count: number
}
```

See `lib/api.ts` for client implementation.

The UI also exposes a lightweight ingestion page at `/ingestion` for admin
workflows. It reuses the same API-key and tenant headers as the Q&A flow and
accepts an optional `x-project-id` value when resource enforcement is enabled.
The page can also import text-based files directly in the browser:

- `.txt`
- `.md` / `.markdown`
- `.csv`
- `.json`
- `.html` / `.htm`
- `.xml`
- `.yaml` / `.yml`
- `.log`

The browser normalizes HTML to visible text and pretty-prints valid JSON before
sending `content` to the backend. Binary formats such as PDF or DOCX still need
an external text extractor before ingestion.

The main `/` page now includes a client-demo mode:

- a premium hero section with the product story
- a guided demo that seeds a support corpus on the configured backend. Use a dedicated demo instance and configure a key with ingestion and QA access under Show advanced.
- a hidden advanced panel for API base, tenant, API key, and session controls
- a recent history panel for replaying the last answers during live walkthroughs

The main workspace now also surfaces:

- backend health from `/health/ready` and `/health/version`
- a runtime config panel for `apiBase`, `tenantId`, `apiKey`, and `projectId`
- a browser-local session id that is reused across Q&A requests
- a recent-session history panel that can repopulate the composer

## Component Architecture

### Ask Component
- Handles question input
- Manages loading state
- Validates input (no empty/whitespace)
- Catches errors (rate limit, unauthorized, etc.)

### Answer Component
- Displays answer text
- Shows sources with metadata
- Displays trace ID for debugging

### Feedback Component
- Helpful/Unhelpful buttons
- Optional comment textarea
- Submission handling
- Sends a 5/1 rating to the backend

### Main Page
- Orchestrates component lifecycle
- Manages state machine (empty → loading → answer → feedback)
- Handles error and rate limit states
- Shows backend readiness/version and persists runtime settings locally
- Stores recent questions and answers in browser history

## Testing

### E2E Tests (Playwright)

Run all tests:
```bash
npm run test:e2e
```

Tests are in `e2e/`:
- `ask-answer-feedback.spec.ts` - Happy path & success flows
- `error-and-rate-limit.spec.ts` - Error handling & edge cases

Test data-testids:
- `ask-input` - Question input field
- `ask-submit` - Submit button
- `answer-text` - Answer display
- `answer-source-item` - Each source item
- `answer-trace-id` - Trace ID display
- `feedback-helpful` - Helpful button
- `feedback-unhelpful` - Unhelpful button
- `feedback-comment` - Comment textarea
- `feedback-submit` - Submit feedback button

### Unit Tests (Vitest + React Testing Library)

Run unit tests:
```bash
npm run test
```

Watch mode:
```bash
npm run test:watch
```

## Dependencies

### Core
- **next** (14) - React framework
- **react** (18) - UI library
- **typescript** - Type safety

### Data & State
- **@tanstack/react-query** - Server state management
- **zustand** - Client state (optional, if needed)
- **zod** - Runtime validation

### UI & Styling
- **tailwindcss** - Utility CSS
- **framer-motion** - Animations
- **clsx** - Conditional classNames

### Testing
- **@playwright/test** - E2E testing
- **vitest** - Unit test runner
- **@testing-library/react** - Component testing
- **jsdom** - DOM environment for tests

### Development
- **eslint** - Code linting
- **prettier** - Code formatting
- **@storybook/react** - Component documentation
- **@typescript-eslint/parser** - TypeScript support in ESLint

## Accessibility

All components built with:
- Semantic HTML
- WCAG AA compliant color contrast (via design tokens)
- Keyboard navigation support
- Focus indicators
- ARIA labels where needed
- Semantic form inputs

## Performance

- Code splitting via Next.js App Router
- Image optimization (if images added)
- CSS-in-JS via Tailwind (zero-runtime)
- Query caching via TanStack Query
- SWC minification

## CI/CD Integration

### GitHub Actions (Example)

```yaml
- Run ESLint
- Run TypeScript type check
- Build app
- Run Playwright E2E tests (with mock API)
- Upload test results
```

Playwright config supports both CI and local modes:
- **CI mode**: Uses mock API fixtures, runs serially, retries enabled
- **Local mode**: Targets real backend, runs in parallel, reuses existing server

## Troubleshooting

### "Cannot find module '@/...'"
- Check `tsconfig.json` baseUrl and paths
- Run `npm install`

### Playwright tests fail locally
- Ensure backend is running on http://localhost:8000
- Set `BASE_URL` env var if backend is on different port
- Run `npm run test:e2e:ui` for interactive debugging

### Port 3000 already in use
- Kill existing process or set `PORT` env var:
  ```bash
  PORT=3001 npm run dev
  ```

### Token CSS variables not loading
- Check `app/globals.css` imports `styles/tokens.css`
- Verify Tailwind config extends from tokens
- Clear `.next` build cache: `rm -rf .next`

## Next Steps

1. Install dependencies: `npm install`
2. Start dev server: `npm run dev`
3. Implement missing components (if any)
4. Add E2E tests for new features
5. Configure environment variables for backend
6. Deploy to your hosting (Vercel recommended for Next.js)

## Resources

- [Next.js Docs](https://nextjs.org/docs)
- [React Docs](https://react.dev)
- [Tailwind CSS](https://tailwindcss.com)
- [Playwright Docs](https://playwright.dev)
- [TanStack Query](https://tanstack.com/query/latest)
- [Framer Motion](https://www.framer.com/motion)
