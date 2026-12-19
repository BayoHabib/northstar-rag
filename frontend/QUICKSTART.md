# 🚀 Quick Start - RAG Frontend

Copy & paste these commands to launch your frontend in 5 minutes.

## Step 1: Navigate to Frontend

```bash
cd frontend
```

## Step 2: Install Dependencies (2-3 min)

```bash
npm install
```

You should see:
```
added 250+ packages in 2m 45s
```

## Step 3: Create Environment

```bash
cp .env.example .env.local
```

Default config should work if backend is at `http://localhost:8000`

## Step 4: Start Development Server

```bash
npm run dev
```

You should see:
```
> rag-ui@0.1.0 dev
> next dev

  ▲ Next.js 14.0.0
  - Local:        http://localhost:3000
  - Environments: .env.local

 ✓ Ready in 1.2s
```

Open browser: **http://localhost:3000**

## Step 5: Test It Works

1. Type a question in the input field
2. Click submit
3. You should see loading state
4. Answer should appear below

## Step 6: Run Tests (Optional but Recommended)

### Unit Tests
```bash
npm test -- --run
```

### E2E Tests (requires backend running)
```bash
npm run test:e2e
```

### View Components
```bash
npm run storybook
# Open http://localhost:6006
```

---

## Troubleshooting

### "Cannot find module" error
```bash
rm -rf node_modules package-lock.json
npm install
```

### Port 3000 already in use
```bash
PORT=3001 npm run dev
```

### API connection errors
- Ensure backend is running: `docker-compose up` (in parent directory)
- Check `NEXT_PUBLIC_API_URL` in `.env.local`
- Backend should be at `http://localhost:8000`

### Tests timeout
- Backend must be running for E2E tests
- Use `npm run test:e2e:ui` for interactive debugging

---

## What's Next?

### Explore Code
- Components: `components/Ask.tsx`, `Answer.tsx`, `Feedback.tsx`
- Styling: `styles/tokens.css` (design system)
- API: `lib/api.ts` (backend integration)

### Modify Styling
- Edit `styles/tokens.css` to change colors
- Tailwind classes auto-reload in dev
- See `TOKENS_README.md` for usage patterns

### Add Features
1. Create component in `components/`
2. Add test in `components/MyComponent.test.tsx`
3. Add Storybook story in `components/MyComponent.stories.tsx`
4. Run tests: `npm test`
5. Verify in Storybook: `npm run storybook`

### Deploy
See `SETUP.md` for production deployment options:
- Vercel (recommended for Next.js)
- Docker
- Traditional VPS

---

## Useful Commands

```bash
npm run dev              # Start dev server
npm run build           # Build for production
npm start               # Run production build
npm test                # Run unit tests
npm run test:e2e        # Run E2E tests
npm run storybook       # View component docs
npm run lint            # Check code quality
npm run format          # Auto-format code
npm run type-check      # Check TypeScript
```

---

## Documentation

- 📖 [README.md](./README.md) - Complete guide
- 🔧 [SETUP.md](./SETUP.md) - Installation & deployment
- 🎨 [TOKENS_README.md](./TOKENS_README.md) - Design tokens
- 📊 [STATUS.md](./STATUS.md) - Project status
- 📝 [WEEK_SUMMARY.md](../WEEK_SUMMARY.md) - What was built

---

## Need Help?

1. Check the appropriate README (see above)
2. Look at component Storybook stories: `npm run storybook`
3. Read inline code comments
4. Check `.env.example` for configuration

---

**Enjoy building! 🎉**
