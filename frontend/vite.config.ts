import { copyFileSync } from 'node:fs'
import react from '@vitejs/plugin-react'
import type { Plugin } from 'vite'
import { defineConfig } from 'vitest/config'

const API = process.env.EVALFORGE_API_URL ?? 'http://127.0.0.1:8020'

/** The public demo is plain files on GitHub Pages, which cannot send headers and answers unknown addresses with 404.html. */
const publicDemo: Plugin = {
  name: 'public-demo',
  transformIndexHtml: () => [{
    tag: 'meta',
    injectTo: 'head-prepend',
    attrs: {
      'http-equiv': 'Content-Security-Policy',
      content: "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'",
    },
  }],
  closeBundle: () => copyFileSync('dist-demo/index.html', 'dist-demo/404.html'),
}

export default defineConfig(({ mode }) => ({
  base: mode === 'demo' ? (process.env.EVALFORGE_DEMO_BASE ?? '/evalforge/') : '/app/',
  plugins: [react(), ...(mode === 'demo' ? [publicDemo] : [])],
  build: {
    license: { fileName: 'licenses.md' }, // of the packages that end up in the build
    assetsInlineLimit: 0, // the page's security policy allows files from this origin only
    outDir: mode === 'demo' ? 'dist-demo' : 'dist',
  },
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
}))
