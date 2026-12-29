import { readFileSync } from 'node:fs'
import { test as base, expect, type Page } from '@playwright/test'

/** Written by `python demo/run_demo.py --ids`, then `python demo/run_agent_demo.py --ids`. */
interface Demo { project_id: string; key: string; dataset_version_id: string; runs: { good: string; weak: string; fixed: string }; agent: { dataset_version_id: string; runs: { good: string; weak: string } } }
export const demo = JSON.parse(readFileSync(process.env.EVALFORGE_DEMO_IDS ?? '../reports/demo-ids.json', 'utf8')) as Demo
export const ADMIN_KEY = process.env.EVALFORGE_ADMIN_KEY ?? 'local-dev-admin-key'

/** Every test also fails if a page breaks, or asks another host for anything. */
export const test = base.extend<{ watched: void }>({
  watched: [async ({ page, baseURL }, use) => {
    const problems: string[] = []
    page.on('pageerror', (error) => problems.push(`page error: ${error.message}`))
    page.on('request', (request) => {
      const { protocol, origin } = new URL(request.url())
      if (protocol.startsWith('http') && origin !== baseURL) problems.push(`request to ${origin}`)
    })
    await use()
    expect(problems).toEqual([])
  }, { auto: true }],
})
export { expect }

export async function signIn(page: Page, key: string) {
  await page.goto('/app/')
  await page.getByLabel('API key').fill(key)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible()
}

/** Signs in without the form, for tests that are about something else. */
export async function haveSession(page: Page, key: string) {
  expect((await page.request.post('/session', { data: { key } })).status()).toBe(201)
}
