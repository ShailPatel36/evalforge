import { readFileSync } from 'node:fs'
import AxeBuilder from '@axe-core/playwright'
import { test as base, expect, type Page } from '@playwright/test'

const { tour } = JSON.parse(readFileSync('demo-data/meta.json', 'utf8'))
const p = `p/${tour.project}`

/** Every test also fails if a page breaks, or asks another host, or the server, for anything but files. */
const test = base.extend<{ watched: void }>({
  watched: [async ({ page, baseURL }, use) => {
    const problems: string[] = []
    page.on('pageerror', (error) => problems.push(`page error: ${error.message}`))
    page.on('console', (m) => { if (m.type() === 'error' && !m.text().includes('404')) problems.push(m.text()) })
    page.on('request', (request) => {
      if (request.url().startsWith('blob:')) return
      if (!request.url().startsWith(baseURL!)) problems.push(`request to ${request.url()}`)
      if (request.method() !== 'GET') problems.push(`${request.method()} ${request.url()}`)
    })
    await use()
    expect(problems).toEqual([])
  }, { auto: true }],
})

async function ready(page: Page, heading: string | RegExp = /./) {
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(heading)
  await expect(page.locator('.loading')).toHaveCount(0)
  await page.evaluate(() => document.fonts.ready)
}

test('the story: worse answers, the reason, and the blocked release', async ({ page }) => {
  await page.goto('./')
  await page.getByRole('link', { name: 'See what got worse' }).click()
  await ready(page, 'Compare runs')
  await expect(page.getByRole('row', { name: /^Correctness/ }).first()).toContainText('Regressed')
  await page.getByRole('link', { name: 'Start of the demo' }).click()

  await page.getByRole('link', { name: 'See the failed cases' }).click()
  await expect(page.getByRole('heading', { name: 'Cases', exact: true })).toBeInViewport()
  await expect(page.getByText('Showing 46 of 100')).toBeVisible()
  await page.getByRole('table', { name: 'Cases' }).or(page.getByLabel('Cases', { exact: true })).getByRole('link').first().click()
  await ready(page, /^Case S\d+$/)
  await expect(page.getByText('Right document not found').first()).toBeVisible()
  await page.getByRole('link', { name: 'Start of the demo' }).click()

  await page.getByRole('link', { name: 'See it blocked' }).click()
  await expect(page.getByRole('heading', { name: 'Release gate' })).toBeInViewport()
  await expect(page.getByText(/checks block this release/)).toBeVisible()
  await page.getByRole('link', { name: 'Start of the demo' }).click()
  await page.getByRole('link', { name: 'See the repaired version pass' }).click()
  await expect(page.getByText('Every check passed.')).toBeVisible()
})

test('a deep link and a reload open the page, although no such file exists', async ({ page }) => {
  const cases = JSON.parse(readFileSync(`demo-data/cases/${tour.weak}.json`, 'utf8'))
  await page.goto(`${p}/runs/${tour.weak}/cases/${Object.keys(cases)[0]}`)
  await ready(page, /^Case S\d+$/)
  await page.reload()
  await ready(page, /^Case S\d+$/)
})

test('filters and going back work', async ({ page }) => {
  await page.goto(`${p}/runs/${tour.weak}`)
  await page.getByLabel('Tag', { exact: true }).selectOption('critical')
  await expect(page.getByText('Showing 10 of 100')).toBeVisible()
  await page.getByLabel('Evaluator', { exact: true }).selectOption('judge_groundedness')
  await expect(page).toHaveURL(/tag=critical.*evaluator=judge_groundedness/)
  await page.getByRole('button', { name: 'Clear filters' }).click()
  await expect(page.getByText('Showing 100 of 100')).toBeVisible()
})

test('a report can be downloaded', async ({ page }) => {
  await page.goto(`${p}/runs/${tour.weak}`)
  await page.getByText('Export', { exact: true }).click()
  const [file] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'Markdown' }).click()])
  expect(file.suggestedFilename()).toBe(`run-${tour.weak}.md`)
  expect(readFileSync(await file.path(), 'utf8')).toContain('# EvalForge report')
})

const caseOf = (run: string) => Object.keys(JSON.parse(readFileSync(`demo-data/cases/${run}.json`, 'utf8')))[2]
const traceOf = (run: string) => Object.keys(JSON.parse(readFileSync(`demo-data/traces/${run}.json`, 'utf8')))[2]
const saved = JSON.parse(readFileSync('demo-data/replies.json', 'utf8'))[tour.project]
const PAGES: [string, string][] = [
  ['first page', './'],
  ['runs', `${p}/runs`],
  ['blocked run', `${p}/runs/${tour.weak}`],
  ['case', `${p}/runs/${tour.weak}/cases/${caseOf(tour.weak)}`],
  ['agent case', `${p}/runs/${tour.agent.weak}/cases/${caseOf(tour.agent.weak)}`],
  ['comparison', `${p}/compare?baseline=${tour.good}&candidate=${tour.weak}`],
  ['traces', `${p}/traces`],
  ['trace', `${p}/traces/${traceOf(tour.agent.weak)}`],
  ['datasets', `${p}/datasets`],
  ['dataset version', `${p}/datasets/versions/${saved['/datasets'].items[0].versions[0].id}`],
  ['configurations', `${p}/configs`],
  ['policies', `${p}/policies`],
  ['Gemini comparison', `p/${tour.real.project}/compare?baseline=${tour.real.good}&candidate=${tour.real.weak}`],
  ['page not found', 'nothing-here'],
]
const CHANGES = /^(New|Add|Import|Create|Cancel run|Check (the gate|again)|Override|Propose a|Publish|Edit|Archive|Finish|Sign out|Start a|Clone|Copy)/

for (const colorScheme of ['light', 'dark'] as const)
  test.describe(colorScheme, () => {
    test.use({ colorScheme })
    for (const [name, path] of PAGES)
      test(`${name}: a saved copy, nothing to change, accessible, fits a phone`, async ({ page }) => {
        await page.goto(path)
        await ready(page)
        await expect(page.getByText(/^Saved demo from .*Nothing can be changed\.$/)).toBeVisible()
        await expect(page.getByRole('button', { name: CHANGES }).or(page.getByRole('link', { name: CHANGES }))).toHaveCount(0)
        await expect(page.getByRole('alert')).toHaveCount(0)
        const scan = async () => {
          const { violations } = await new AxeBuilder({ page }).analyze()
          expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => `${n.target} ${n.failureSummary}`).join(' | ')}`)).toEqual([])
        }
        await scan()
        for (const width of [375, 320]) {
          await page.setViewportSize({ width, height: 800 })
          expect(await page.evaluate(() => document.documentElement.scrollWidth), `page width at ${width} px`).toBeLessThanOrEqual(width)
        }
        await scan()
      })
  })
