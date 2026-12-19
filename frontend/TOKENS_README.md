# Design Tokens v1 Implementation

## Overview

This directory contains the design tokens implementation for the RAG UI system. Tokens are defined once and used consistently across CSS, Tailwind, and JavaScript.

## File Structure

```
frontend/
├── styles/
│   └── tokens.css          # CSS variables (reference implementation)
├── lib/
│   └── tokens.ts           # TypeScript token export + helpers
├── tailwind.config.ts      # Tailwind configuration using tokens
└── README.md               # This file
```

## Usage Patterns

### Pattern 1: CSS / Tailwind (Recommended for most cases)

```tsx
// In JSX, use Tailwind classes which map to CSS variables
<div className="bg-surface text-text p-4 rounded-md shadow-md">
  <h1 className="text-h2 text-brand">Hello</h1>
  <p className="text-body text-text-secondary">Description</p>
</div>
```

### Pattern 2: Inline Styles (When Tailwind insufficient)

```tsx
// Use CSS variables for dynamic inline styles
<div style={{
  backgroundColor: 'var(--color-surface)',
  color: 'var(--color-text)',
  padding: 'var(--space-4)',
  borderRadius: 'var(--radius-md)',
  boxShadow: 'var(--shadow-sm)',
}}>
  Content
</div>
```

### Pattern 3: JavaScript/TypeScript

```tsx
import { tokens, semanticTokens, getTokenValue } from '@/lib/tokens';

// Direct access to token values
const primaryColor = tokens.colors.brand.default;
const buttonPadding = tokens.spacing[4];

// Semantic access for UI components
const successColor = semanticTokens.states.success;

// Programmatic access
const value = getTokenValue('colors.brand.strong'); // '#145845'
```

## Color System

### Semantic Colors

- **Brand**: Primary action and interactive elements (`#1f7a63`)
- **Success**: Positive actions, confirmations (`#1a8f4b`)
- **Warning**: Caution, warnings (`#b7791f`)
- **Error**: Errors, destructive actions (`#c53030`)
- **Info**: Informational messages (`#2c5aa0`)

### Neutral Colors

- **Text**: Primary text (`#1f2a1f`)
- **Text Secondary**: Secondary information (`#5b665b`)
- **Muted**: Disabled, muted states (`#8a938a`)
- **Border**: Dividers, borders (`#d7ddd4`)
- **Surface**: Cards, containers (`#ffffff`)
- **Background**: Page background (`#f6f7f4`)

## Typography Scale

| Type | Size | Line Height | Weight | Use Case |
|------|------|-------------|--------|----------|
| Display | 48px | 56px | 700 | Page titles, hero text |
| H1 | 36px | 44px | 700 | Section headers |
| H2 | 30px | 38px | 650 | Subsection headers |
| H3 | 24px | 32px | 650 | Content headers |
| H4 | 20px | 28px | 650 | Minor headers |
| Body | 16px | 24px | 400 | Regular text |
| Body Strong | 16px | 24px | 600 | Emphasized text |
| Caption | 14px | 20px | 400 | Helper text, labels |
| Caption Strong | 14px | 20px | 600 | Emphasized labels |
| Code | 14px | 20px | 500 | Code blocks, inline code |

## Spacing Scale

Base unit: 4px

```
--space-1:  4px    --space-6:  24px   --space-20: 80px
--space-2:  8px    --space-8:  32px   --space-24: 96px
--space-3:  12px   --space-10: 40px
--space-4:  16px   --space-12: 48px
            --space-16: 64px
```

## Accessibility

### WCAG AA Contrast

All token combinations are designed to meet WCAG AA contrast requirements (4.5:1 for normal text, 3:1 for large text).

**Focus Rings:**
- Default: 3px brand focus ring
- Error: 3px error focus ring
- Always apply to interactive elements

### Dark Mode (Future)

High contrast mode is already supported via `prefers-contrast: more`. Dark mode tokens will be added in UX-P2 or P3.

## Extending Tokens

### Adding New Color

1. Add CSS variable in `styles/tokens.css`:
```css
--color-new: #xyz;
```

2. Add to `frontend/lib/tokens.ts`:
```typescript
colors: {
  new: '#xyz',
}
```

3. Add to `tailwind.config.ts`:
```typescript
new: 'var(--color-new)',
```

### Adding New Spacing Value

1. Add to `styles/tokens.css`:
```css
--space-28: 112px;
```

2. Add to `frontend/lib/tokens.ts` and `tailwind.config.ts`

## Testing Tokens

### Visual Tests

```bash
# Start dev server and check color/spacing visually
npm run dev
# Open http://localhost:3000/storybook (once Storybook is set up)
```

### Contrast Tests

```bash
# Use Lighthouse DevTools
# Or install contrast checking tool: npm install @axe-core/react
```

## Next Steps (UX-P2+)

- [ ] Implement dark mode tokens
- [ ] Add Storybook integration for visual testing
- [ ] Add token documentation component
- [ ] Implement theme switcher UI
- [ ] Add animation/transition presets

## References

- CSS Variables: `frontend/styles/tokens.css`
- TypeScript Exports: `frontend/lib/tokens.ts`
- Tailwind Config: `frontend/tailwind.config.ts`
- Related Tickets: UX-P1-02, UX-P2-01, UX-P3-01

---

**Last Updated**: 2026-04-23  
**Version**: 1.0 (MVP)
