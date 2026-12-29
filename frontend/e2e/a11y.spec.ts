import AxeBuilder from '@axe-core/playwright'
import type { Page } from '@playwright/test'
import { ADMIN_KEY, demo, expect, haveSession, test } from './setup'

const p = `/p/${demo.project_id}`
const weak = `${p}/runs/${demo.runs.weak}`
type Ids = { project: string; case: string; trace: string; dataset: string; config: string; policy: string; review: string; finished: string; answer: string; proposal: string }

/** Two reviews with made-up ratings that disagree, one of them finished, and a proposed case. Made once in each test process. */
let made: Promise<Pick<Ids, 'review' | 'finished' | 'answer' | 'proposal'>> | undefined
async function makeReviewAndProposal(page: Page, trace: string, dataset: string) {
  const headers = { 'X-Project-Id': demo.project_id, 'X-EvalForge': 'dashboard' }
  const post = async (path: string, data: object) => {
    const reply = await page.request.post(path, { headers, data })
    expect(reply.status(), path).toBe(201)
    return reply.json()
  }
  const reviewers = ['Test one', 'Test two']
  const makeReview = async (name: string) => {
    const review = await post('/review-sets', { name: `${name} ${Date.now()}-${process.pid}`, questions: ['correctness', 'groundedness'], reviewers, run_ids: [demo.runs.weak], limit: 3 })
    const [first] = await (await page.request.get(`/review-sets/${review.id}/items?reviewer=Test%20one`, { headers })).json()
    for (const [reviewer, correctness] of [['Test one', 'pass'], ['Test two', 'fail']])
      await post(`/review-items/${first.id}/ratings`, { reviewer, answers: { correctness, groundedness: 'pass' }, note: 'Made up for this test' })
    return { id: review.id as string, answer: first.id as string }
  }
  const open = await makeReview('Accessibility test')
  const finished = await makeReview('Finished test')
  expect((await page.request.post(`/review-sets/${finished.id}/finish`, { headers })).status()).toBe(200)
  const { case: draft } = await (await page.request.get(`/traces/${trace}/case-draft`, { headers })).json()
  const proposal = await post('/case-proposals', { trace_id: trace, dataset_id: dataset, case: draft, note: 'Made up for this test', proposed_by: 'Test one' })
  return { review: open.id, finished: finished.id, answer: open.answer, proposal: proposal.id }
}

async function findIds(page: Page): Promise<Ids> {
  const get = async (path: string) => (await page.request.get(path, { headers: { 'X-Project-Id': demo.project_id } })).json()
  const [cases, datasets, configs, policies] = await Promise.all(
    [`/runs/${demo.runs.weak}/cases?evaluator=tool_arguments&result=fail`, '/datasets', '/configs', '/gate-policies'].map(get))
  const trace = cases.items[0].trace_id
  const dataset = datasets.items.find((d: { name: string }) => d.name === 'support').id
  made ??= makeReviewAndProposal(page, trace, dataset)
  return { ...(await made), project: p, case: cases.items[0].run_case_id, trace, dataset, config: configs.items.find((c: { name: string }) => c.name === 'support-assistant').id, policy: policies.items[0].id }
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
  ['propose a case', 'Propose a test case', (x) => `${p}/traces/${x.trace}/propose`],
  ['proposed cases', 'Proposed cases', () => `${p}/datasets/proposals`],
  ['proposed case', /^Proposed case/, (x) => `${p}/datasets/proposals/${x.proposal}`],
  ['reviews', 'Reviews', () => `${p}/reviews`],
  ['new review', 'New review', () => `${p}/reviews/new`],
  ['review', /^Accessibility test/, (x) => `${p}/reviews/${x.review}?as=Test%20one`],
  ['rate an answer', /^Answer 1 of 3/, (x) => `${p}/reviews/${x.review}/rate/${x.answer}?as=Test%20one`],
  ['judges still hidden', 'Judges and reviewers', (x) => `${p}/reviews/${x.review}/agreement`],
  ['finished review', /^Finished test/, (x) => `${p}/reviews/${x.finished}?as=Test%20one`],
  ['judges and reviewers', 'Judges and reviewers', (x) => `${p}/reviews/${x.finished}/agreement`],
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

    const DIALOGS: [path: (ids: Ids) => string, button: string][] = [
      [() => '/projects', 'New project'], [() => weak, 'Check again'], [() => `${p}/datasets`, 'New dataset'], [() => `${p}/settings`, 'New key'],
      [() => `${p}/settings`, 'Archive project'], [(x) => `${weak}/cases/${x.case}`, 'Override Correctness'], [(x) => `${p}/datasets/proposals/${x.proposal}`, 'Reject'],
    ]
    for (const [path, button] of DIALOGS)
      test(`"${button}" dialog: no axe violations`, async ({ page }) => {
        await haveSession(page, ADMIN_KEY)
        await page.goto(`/app${path(await findIds(page))}`)
        await ready(page)
        if (button === 'Reject') await page.getByLabel('Your name').fill('Test one')
        await page.getByRole('button', { name: button }).click()
        await expect(page.getByRole('dialog').getByRole('textbox').or(page.getByRole('dialog').getByRole('combobox')).first()).toBeVisible()
        await expectAccessible(page)
        for (const width of [375, 320]) {
          await page.setViewportSize({ width, height: 800 })
          expect(await page.evaluate(() => document.documentElement.scrollWidth), `page width at ${width} px`).toBeLessThanOrEqual(width)
        }
        await expectAccessible(page)
      })
  })
}
