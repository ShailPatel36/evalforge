import { defineConfig, devices } from '@playwright/test'

/** Tests the public demo as plain files. Needs only `npm run build:demo`, or EVALFORGE_DEMO_URL for a published one. */
const published = process.env.EVALFORGE_DEMO_URL
export default defineConfig({
  testDir: 'e2e-demo',
  workers: 2,
  fullyParallel: true, // the tests only read files
  timeout: 60_000,
  expect: { timeout: 10_000 },
  forbidOnly: Boolean(process.env.CI),
  reporter: [['list']],
  use: { ...devices['Desktop Chrome'], baseURL: published ?? 'http://127.0.0.1:8023/evalforge/', trace: 'retain-on-failure' },
  webServer: published ? undefined : { command: 'node scripts/serve-demo.mjs', url: 'http://127.0.0.1:8023/evalforge/', reuseExistingServer: !process.env.CI },
})
