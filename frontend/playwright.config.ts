import { defineConfig, devices } from '@playwright/test'

/** Needs a running EvalForge that holds the demo project. See "Browser tests" in the README. */
export default defineConfig({
  testDir: 'e2e',
  workers: 2,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  forbidOnly: Boolean(process.env.CI),
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    ...devices['Desktop Chrome'],
    baseURL: process.env.EVALFORGE_API_URL ?? 'http://127.0.0.1:8021',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
})
