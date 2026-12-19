# Frontend Setup & Deployment Guide

## Prerequisites

- **Node.js** 18+ (LTS recommended)
- **npm** 9+ or **yarn** 4+
- **Backend API** running on http://localhost:8000 (or configured via `NEXT_PUBLIC_API_URL`)

## Installation & First Run

### 1. Install Dependencies

```bash
cd frontend
npm install
```

This installs all dependencies defined in `package.json`:
- Next.js 14 + React 18
- TanStack Query (data fetching)
- Tailwind CSS + tokens
- Playwright (E2E testing)
- Vitest + RTL (unit testing)
- ESLint + Prettier (code quality)
- Storybook (component documentation)

**Installation time**: ~2-3 minutes (varies by network)

### 2. Environment Configuration

Copy the example environment file:

```bash
cp .env.example .env.local
```

Edit `.env.local`:

```env
NEXT_PUBLIC_API_URL=http://localhost:8000
# Optional:
# NEXT_PUBLIC_API_KEY=your-api-key
# NEXT_PUBLIC_TENANT_ID=your-tenant-id
```

**Note**: `NEXT_PUBLIC_*` variables are embedded in the client bundle. Use only for non-sensitive config.

### 3. Start Development Server

```bash
npm run dev
```

Server runs on http://localhost:3000

**Output**:
```
> rag-ui@0.1.0 dev
> next dev

  ▲ Next.js 14.0.0
  - Local:        http://localhost:3000
  - Environments: .env.local

 ✓ Ready in 1.2s
```

Open [http://localhost:3000](http://localhost:3000) in your browser. You should see:
- Title: "Support Assistant"
- Input field for questions
- Submit button

**Troubleshooting dev server**:
- "Port 3000 already in use": `PORT=3001 npm run dev`
- "Cannot find module errors": `rm -rf .next node_modules && npm install`
- "API connection errors": Check `NEXT_PUBLIC_API_URL` and backend is running

### 4. Run Tests

#### Unit Tests (Vitest + React Testing Library)

```bash
# Run all tests once
npm test

# Watch mode (re-run on file changes)
npm run test:watch

# UI mode (interactive dashboard)
npm run test:ui
```

**Example output**:
```
✓ components/Ask.test.tsx (5 tests)
  ✓ renders input field and submit button
  ✓ disables submit button when input is empty
  ✓ enables submit button when input has text
  ✓ shows title and description
  ✓ handles form submission

Test Files  1 passed (1)
Tests      5 passed (5)
```

#### E2E Tests (Playwright)

```bash
# Run all E2E tests
npm run test:e2e

# Interactive UI mode (recommended for debugging)
npm run test:e2e:ui

# Run specific test file
npx playwright test e2e/ask-answer-feedback.spec.ts

# Run with headless browser off (see what's happening)
npx playwright test --headed

# Generate test report
npx playwright test --reporter=html
```

**E2E Test Coverage**:
- `ask-answer-feedback.spec.ts` - Happy path flows (7 tests)
  - E2E-01: Ask question → receive answer
  - E2E-02: Display sources
  - E2E-03: Show trace ID
  - E2E-04: Submit helpful feedback
  - E2E-05: Submit unhelpful feedback with comment
  - E2E-06: Rate limit error
  - E2E-07: Error recovery
- `error-and-rate-limit.spec.ts` - Error scenarios (6 tests)
  - Rate limit after quota exceeded
  - Loading state shown
  - Input disabled during load
  - Empty input validation
  - Whitespace validation
  - Recovery after error

**Playwright setup**: Runs against `http://localhost:3000` (dev server) or uses mock API in CI.

### 5. Code Quality Checks

```bash
# Lint (ESLint)
npm run lint

# Format code (Prettier)
npm run format

# Type checking (TypeScript)
npm run type-check
```

**Pre-commit hook** (optional, recommended):
Install `husky` and `lint-staged` to auto-run checks before git commits.

### 6. Build for Production

```bash
npm run build
npm start
```

**Build process**:
1. Compiles Next.js app
2. Optimizes code with SWC
3. Generates static files
4. Creates `.next` directory (~50-100MB)

**Output**:
```
> rag-ui@0.1.0 build
> next build

  ▲ Next.js 14.0.0
  ✓ Compiled client and server successfully
  ✓ Linting and type checking
  ✓ Static pages generated
  ✓ Data fetches collected

 ✨ Done
```

**Start production server**:
```bash
npm start
# Listening on http://localhost:3000
```

## Component Architecture

### Main Components

**Ask** (`components/Ask.tsx`)
- Input field for questions
- Validation (no empty/whitespace)
- Loading state
- Error handling
- Data-testid: `ask-input`, `ask-submit`

**Answer** (`components/Answer.tsx`)
- Displays answer text
- Shows source items
- Displays trace ID
- Data-testid: `answer-text`, `answer-source-item`, `answer-trace-id`

**Feedback** (`components/Feedback.tsx`)
- Helpful/Unhelpful buttons
- Optional comment textarea
- Submit feedback
- Data-testid: `feedback-helpful`, `feedback-unhelpful`, `feedback-comment`, `feedback-submit`

### State Flow

```
[Empty] 
  ↓
[Ask] → Form submission
  ↓
[Loading] → Network request
  ↓
[Answer] → Display result + Feedback buttons
  ↓
[Feedback Submitted] → Show success message
```

Error states: `rate-limited`, `error` (displayed as toasts/alerts)

## Design Tokens

All styling uses design tokens defined in `styles/tokens.css`:

- **Colors**: Brand colors + semantic (success, warning, error)
- **Typography**: Display/H1-H4/Body/Caption with scales
- **Spacing**: 4px scale (1px-96px)
- **Radius**: xs/sm/md/lg/xl/full
- **Shadows**: xs/sm/md/lg/xl

See [TOKENS_README.md](./TOKENS_README.md) for usage patterns.

## API Integration

Backend API endpoints (defined in `lib/api.ts`):

### POST /qa/answer
```json
Request: { "question": "What is...?" }
Response: { 
  "answer": "...",
  "sources": [{ "title": "...", "content": "..." }],
  "trace_id": "uuid"
}
```

### POST /qa/feedback
```json
Request: { 
  "trace_id": "uuid",
  "helpful": true,
  "comment": "Great! More specific please"
}
Response: { "success": true, "trace_id": "uuid" }
```

**Error Handling**:
- **429**: Rate limit exceeded → Show "Too many requests" message
- **401**: Unauthorized → Check API key / auth headers
- **500**: Server error → Show "An error occurred" message
- **Network error**: Catch and display generic error

## Storybook (Component Documentation)

```bash
npm run storybook
# Opens http://localhost:6006
```

Build static Storybook for deployment:

```bash
npm run build-storybook
# Generates storybook-static/
```

To add component stories, create `.stories.tsx` files alongside components:

```typescript
import type { Meta, StoryObj } from "@storybook/react";
import { Ask } from "./Ask";

const meta: Meta<typeof Ask> = {
  component: Ask,
  tags: ["autodocs"],
};

export default meta;

export const Default: StoryObj<typeof Ask> = {
  args: {
    onStateChange: () => {},
    onAnswerReceived: () => {},
    onError: () => {},
  },
};
```

## Deployment

### Vercel (Recommended for Next.js)

1. Push to GitHub
2. Connect repo to Vercel: https://vercel.com/new
3. Configure environment variables
4. Deploy (automatic on push to main)

### Docker

Create `Dockerfile`:

```dockerfile
FROM node:18-alpine AS base
WORKDIR /app
COPY package*.json ./
RUN npm ci

FROM base AS builder
COPY . .
RUN npm run build

FROM node:18-alpine AS runner
WORKDIR /app
ENV NODE_ENV=production
COPY --from=builder /app/public ./public
COPY --from=builder /app/.next/standalone ./
COPY --from=builder /app/.next/static ./.next/static

EXPOSE 3000
CMD ["node", "server.js"]
```

Build and run:

```bash
docker build -t rag-ui:latest .
docker run -p 3000:3000 -e NEXT_PUBLIC_API_URL=http://backend:8000 rag-ui:latest
```

### Environment Variables for Production

```env
NEXT_PUBLIC_API_URL=https://api.example.com
NODE_ENV=production
```

## Monitoring & Observability

### Analytics (PostHog)

Add to `app/layout.tsx` (future implementation):

```typescript
import PostHog from "@/lib/posthog";

<PostHog />
```

### Error Monitoring (Sentry)

Initialize in `lib/sentry.ts` (future implementation):

```typescript
import * as Sentry from "@sentry/nextjs";

Sentry.init({
  dsn: process.env.NEXT_PUBLIC_SENTRY_DSN,
  environment: process.env.NODE_ENV,
});
```

## Performance Tips

1. **Optimize images**: Use Next.js `<Image>` component
2. **Code splitting**: Automatic via App Router
3. **Caching**: TanStack Query handles server state caching
4. **Database queries**: Offload heavy work to backend
5. **API requests**: Batch requests when possible
6. **Bundle analysis**: `npm install --save-dev @next/bundle-analyzer`

## Development Workflow

### Typical Day

```bash
# 1. Start dev server
npm run dev

# 2. Make changes to components
# Files auto-reload in browser

# 3. Run tests
npm run test:watch

# 4. Format code before commit
npm run format
npm run lint

# 5. Build & verify before pushing
npm run build
npm start
```

### Git Workflow

```bash
git checkout -b feature/new-component
# Make changes...
npm run lint && npm test && npm run test:e2e
git add .
git commit -m "feat: add new component with tests"
git push origin feature/new-component
# Create Pull Request → CI/CD runs tests → Merge → Deploy
```

## CI/CD Pipeline (GitHub Actions)

Create `.github/workflows/ci.yml`:

```yaml
name: CI

on: [push, pull_request]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - uses: actions/setup-node@v3
        with:
          node-version: 18
      - run: npm ci
      - run: npm run lint
      - run: npm run type-check
      - run: npm test
      - run: npm run build
      - run: npm run test:e2e
```

## Troubleshooting

| Issue | Solution |
|-------|----------|
| `npm ERR! code ERESOLVE` | Run `npm install --legacy-peer-deps` |
| Port 3000 in use | `lsof -i :3000 \| grep LISTEN \| awk '{print $2}' \| xargs kill -9` |
| Tailwind styles not loading | Clear cache: `rm -rf .next` |
| Tests timeout | Increase timeout: `timeout: 30000` in vitest.config.ts |
| Playwright tests fail | Run: `npx playwright install` |
| API 404 errors | Check backend URL in `.env.local` |

## Next Steps

1. ✅ Install dependencies
2. ✅ Run dev server
3. ✅ Test happy path in browser
4. ✅ Run E2E tests
5. 📋 Customize styling with brand colors
6. 📋 Add authentication (if needed)
7. 📋 Configure analytics
8. 📋 Deploy to production

## Resources

- [Next.js Documentation](https://nextjs.org/docs)
- [React Documentation](https://react.dev)
- [TanStack Query Guide](https://tanstack.com/query/latest)
- [Playwright Testing](https://playwright.dev)
- [Tailwind CSS](https://tailwindcss.com)
- [Vitest Documentation](https://vitest.dev)

---

**Questions?** Check the main [README.md](./README.md) or component-specific documentation in each file.
