import type { Config } from 'tailwindcss';

const config: Config = {
  content: {
    relative: true,
    files: [
    './pages/**/*.{js,ts,jsx,tsx,mdx}',
    './components/**/*.{js,ts,jsx,tsx,mdx}',
    './app/**/*.{js,ts,jsx,tsx,mdx}',
    ],
  },
  theme: {
    extend: {
      colors: {
        bg: 'var(--color-bg)',
        surface: 'var(--color-surface)',
        text: 'var(--color-text)',
        'text-secondary': 'var(--color-text-secondary)',
        muted: 'var(--color-muted)',
        border: 'var(--color-border)',
        'border-light': 'var(--color-border-light)',
        
        brand: {
          DEFAULT: 'var(--color-brand)',
          strong: 'var(--color-brand-strong)',
          light: 'var(--color-brand-light)',
          pale: 'var(--color-brand-pale)',
        },
        
        success: {
          DEFAULT: 'var(--color-success)',
          light: 'var(--color-success-light)',
        },
        
        warning: {
          DEFAULT: 'var(--color-warning)',
          light: 'var(--color-warning-light)',
        },
        
        error: {
          DEFAULT: 'var(--color-error)',
          light: 'var(--color-error-light)',
        },
        
        info: {
          DEFAULT: 'var(--color-info)',
          light: 'var(--color-info-light)',
        },
      },
      
      borderRadius: {
        xs: 'var(--radius-xs)',
        sm: 'var(--radius-sm)',
        md: 'var(--radius-md)',
        lg: 'var(--radius-lg)',
        xl: 'var(--radius-xl)',
        full: 'var(--radius-full)',
      },
      
      boxShadow: {
        xs: 'var(--shadow-xs)',
        sm: 'var(--shadow-sm)',
        md: 'var(--shadow-md)',
        lg: 'var(--shadow-lg)',
        xl: 'var(--shadow-xl)',
        none: 'var(--shadow-none)',
      },
      
      spacing: {
        0: 'var(--space-0)',
        1: 'var(--space-1)',
        2: 'var(--space-2)',
        3: 'var(--space-3)',
        4: 'var(--space-4)',
        6: 'var(--space-6)',
        8: 'var(--space-8)',
        10: 'var(--space-10)',
        12: 'var(--space-12)',
        16: 'var(--space-16)',
        20: 'var(--space-20)',
        24: 'var(--space-24)',
      },
      
      fontSize: {
        display: [
          'var(--font-size-display)',
          {
            lineHeight: 'var(--font-line-height-display)',
            fontWeight: 'var(--font-weight-display)',
          },
        ],
        h1: [
          'var(--font-size-h1)',
          {
            lineHeight: 'var(--font-line-height-h1)',
            fontWeight: 'var(--font-weight-h1)',
          },
        ],
        h2: [
          'var(--font-size-h2)',
          {
            lineHeight: 'var(--font-line-height-h2)',
            fontWeight: 'var(--font-weight-h2)',
          },
        ],
        h3: [
          'var(--font-size-h3)',
          {
            lineHeight: 'var(--font-line-height-h3)',
            fontWeight: 'var(--font-weight-h3)',
          },
        ],
        h4: [
          'var(--font-size-h4)',
          {
            lineHeight: 'var(--font-line-height-h4)',
            fontWeight: 'var(--font-weight-h4)',
          },
        ],
        body: [
          'var(--font-size-body)',
          {
            lineHeight: 'var(--font-line-height-body)',
            fontWeight: 'var(--font-weight-body)',
          },
        ],
        'body-strong': [
          'var(--font-size-body-strong)',
          {
            lineHeight: 'var(--font-line-height-body-strong)',
            fontWeight: 'var(--font-weight-body-strong)',
          },
        ],
        caption: [
          'var(--font-size-caption)',
          {
            lineHeight: 'var(--font-line-height-caption)',
            fontWeight: 'var(--font-weight-caption)',
          },
        ],
        'caption-strong': [
          'var(--font-size-caption-strong)',
          {
            lineHeight: 'var(--font-line-height-caption-strong)',
            fontWeight: 'var(--font-weight-caption-strong)',
          },
        ],
        code: [
          'var(--font-size-code)',
          {
            lineHeight: 'var(--font-line-height-code)',
            fontWeight: 'var(--font-weight-code)',
          },
        ],
      },
      
      fontFamily: {
        base: 'var(--font-family-base)',
        mono: 'var(--font-family-mono)',
      },
      
      transitionDuration: {
        default: 'var(--transition-default)',
        subtle: 'var(--transition-subtle)',
      },
      
      zIndex: {
        dropdown: 'var(--z-dropdown)',
        sticky: 'var(--z-sticky)',
        'modal-backdrop': 'var(--z-modal-backdrop)',
        modal: 'var(--z-modal)',
        tooltip: 'var(--z-tooltip)',
      },
    },
  },
  plugins: [],
};

export default config;
