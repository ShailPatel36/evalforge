import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

const API = process.env.EVALFORGE_API_URL ?? 'http://127.0.0.1:8020'

export default defineConfig({
  base: '/app/',
  plugins: [react()],
  build: { assetsInlineLimit: 0 }, // the page's security policy allows files from this origin only
  server: {
    host: '127.0.0.1', // the address in the README; 'localhost' may mean only [::1]
    port: 5180,
    strictPort: true,
    // In development the page and the API still share one origin, so the session cookie works as in production.
    proxy: { '^/(?!app(/|$)|@)': API },
  },
  test: {
    include: ['src/**/*.test.{ts,tsx}'], // e2e/ belongs to Playwright
    environment: 'jsdom',
    globals: true,
    setupFiles: 'src/test/setup.ts',
    restoreMocks: true,
    // Each worker holds a whole browser page in memory. More than four were slower and failed at random on a busy laptop.
    maxWorkers: 4,
    testTimeout: 15_000,
  },
})
