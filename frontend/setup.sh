#!/bin/bash

# RAG UI Frontend - Quick Setup Script
# Runs all setup steps to get the project ready

set -e

echo "🚀 RAG Frontend Setup"
echo "===================="

# Check Node.js version
NODE_VERSION=$(node -v)
echo "✓ Node.js version: $NODE_VERSION"

# Create .env.local if it doesn't exist
if [ ! -f ".env.local" ]; then
    echo "📝 Creating .env.local..."
    cp .env.example .env.local
    echo "✓ .env.local created (using defaults)"
else
    echo "✓ .env.local already exists"
fi

# Install dependencies
echo ""
echo "📦 Installing dependencies..."
npm install

# Run type checking
echo ""
echo "🔍 Type checking..."
npm run type-check

# Run linting
echo ""
echo "✨ Checking code quality..."
npm run lint

# Run unit tests
echo ""
echo "🧪 Running unit tests..."
npm test -- --run

echo ""
echo "✅ Setup complete!"
echo ""
echo "📍 Next steps:"
echo "  1. Start dev server:     npm run dev"
echo "  2. Open browser:         http://localhost:3000"
echo "  3. Run E2E tests:        npm run test:e2e"
echo "  4. View Storybook:       npm run storybook"
echo ""
echo "📚 Documentation:"
echo "  - Frontend README:       ./README.md"
echo "  - Setup guide:           ./SETUP.md"
echo "  - Design tokens:         ./TOKENS_README.md"
echo ""
echo "Happy coding! 🎉"
