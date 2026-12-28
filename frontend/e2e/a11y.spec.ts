import AxeBuilder from '@axe-core/playwright'
import type { Page } from '@playwright/test'
import { ADMIN_KEY, demo, expect, haveSession, test } from './setup'

const p = `/p/${demo.project_id}`
const weak = `${p}/runs/${demo.runs.weak}`
type Ids = { project: string; case: string; trace: string; dataset: string; config: string; policy: string }

async function findIds(page: Page): Promise<Ids> {
  const get = async (path: string) => (await page.request.get(path, { headers: { 'X-Project-Id': demo.project_id } })).json()
  const [cases, datasets, configs, policies] = await Promise.all(
    [`/runs/${demo.runs.weak}/cases?evaluator=tool_arguments&result=fail`, '/datasets', '/configs', '/gate-policies'].map(get))
  return { project: p, case: cases.items[0].run_case_id, trace: cases.items[0].trace_id, dataset: datasets.items[0].id, config: configs.items[0].id, policy: policies.items[0].id }
}

const PAGES: [name: string, heading: string | RegExp, path: (ids: Ids) => string][] = [
  ['projects', 'Projects', () => '/projects'],
  ['runs', 'Runs', () => `${p}/runs`],
  ['new run', 'New run', () => `${p}/runs/new`],
  ['run', 'support-assistant v2', () => weak],
  ['case', /^Case S\d+$/, (x) => `${weak}/cases/${x.case}`],
  ['compare', 'Compare runs', () => `${p}/compare?baseline=${demo.runs.good}&candidate=${demo.runs.weak}`],
  ['traces', 'Traces', () => `${p}/traces`],
  ['trace', /./, (x) => `${p}/traces/${x.trace}`],
  ['datasets', 'Datasets', () => `${p}/datasets`],
  ['import', 'Import cases into support', (x) => `${p}/datasets/${x.dataset}/import`],
  ['dataset version', 'support v1', () => `${p}/datasets/versions/${demo.dataset_version_id}`],
  ['configurations', 'Configurations', () => `${p}/configs`],
  ['configuration form', 'New version of support-assistant', (x) => `${p}/configs/new?from=${x.config}`],
  ['policies', 'Release policies', () => `${p}/policies`],
  ['policy form', 'New version of support-release', (x) => `${p}/policies/new?from=${x.policy}`],
  ['settings', 'Settings', () => `${p}/settings`],
  ['page not found', 'Page not found', () => `${p}/nothing-here`],
]

async function ready(page: Page, heading: string | RegExp = /./) {
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(heading)
  await expect(page.locator('.loading')).toHaveCount(0)
  await page.evaluate(() => document.fonts.ready)
}

async function expectAccessible(page: Page) {
  const { violations } = await new AxeBuilder({ page }).analyze()
  expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => `${n.target} ${n.failureSummary}`).join(' | ')}`)).toEqual([])
}

for (const colorScheme of ['light', 'dark'] as const) {
  test.describe(colorScheme, () => {
    test.use({ colorScheme })

    test('sign-in', async ({ page }) => {
      await page.goto('/app/')
      await ready(page)
      await expectAccessible(page)
    })

    for (const [name, heading, path] of PAGES)
      test(`${name}: no axe violations, no sideways scroll on a phone`, async ({ page }) => {
        await haveSession(page, ADMIN_KEY)
        await page.goto(`/app${path(await findIds(page))}`)
        await ready(page, heading)
        await expectAccessible(page)
        for (const width of [375, 320]) {
          await page.setViewportSize({ width, height: 800 })
          expect(await page.evaluate(() => document.documentElement.scrollWidth), `page width at ${width} px`).toBeLessThanOrEqual(width)
        }
        await expectAccessible(page)
      })

    const DIALOGS: [path: string, button: string][] = [
      ['/projects', 'New project'], [weak, 'Check again'], [`${p}/datasets`, 'New dataset'], [`${p}/settings`, 'New key'], [`${p}/settings`, 'Archive project'],
    ]
    for (const [path, button] of DIALOGS)
      test(`"${button}" dialog: no axe violations`, async ({ page }) => {
        await haveSession(page, ADMIN_KEY)
        await page.goto(`/app${path}`)
        await ready(page)
        await page.getByRole('button', { name: button }).click()
        await expect(page.getByRole('dialog').getByRole('textbox').or(page.getByRole('dialog').getByRole('combobox')).first()).toBeVisible()
        await expectAccessible(page)
      })
  })
}
