import { act, screen, waitFor, within } from '@testing-library/react'
import { vi } from 'vitest'
import { KEY_SESSION, PROJECT, cases, metric, page, run, runCase } from '../test/data'
import { fakeApi, open, problem } from '../test/render'

const FAILED = runCase('S009', { judge_correctness: 'fail', tool_arguments: 'not_applicable' }, { tags: ['critical'] })
const setup = (detail: unknown = run(), list: unknown = cases([FAILED], 100), session: unknown = KEY_SESSION) =>
  fakeApi({ 'GET /session': session, 'GET /runs/r1': detail, 'GET /runs/r1/cases': list, 'GET /runs/r1/gate-results': page() })
const row = (name: string) => screen.getByRole('row', { name: new RegExp(name) })
const progress = (succeeded: number, more = {}) =>
  ({ total: 100, pending: 100 - succeeded, running: 0, succeeded, app_failed: 0, skipped: 0, ...more })

test('every rate shows its denominator, and simulated numbers say so', async () => {
  setup()
  open('/p/p1/runs/r1')
  expect(await screen.findByRole('heading', { name: 'support-assistant v2' })).toBeVisible()
  expect(row('^Correctness')).toHaveTextContent('48 of 100')
  expect(row('^Tool arguments')).toHaveTextContent('22 of 27')
  expect(row('^Tool arguments')).toHaveTextContent('27 of 27')
  expect(row('^Tool arguments')).toHaveTextContent('73')
  expect(screen.getAllByText('Simulated')[0]).toBeVisible()
  expect(screen.getByText('support v1 (holdout)')).toBeVisible()
  expect(screen.getByText('Estimated app cost').nextSibling).toHaveTextContent('$0.0126')
  expect(screen.getByText('Latency p95').nextSibling).toHaveTextContent('714 ms')
})

test('missing numbers say Not available, never zero', async () => {
  setup(run({}, { p50_ms: null, p95_ms: null, app_cost_usd: null, evaluators: { regex: metric(0, 0, { errors: 100 }) } }))
  open('/p/p1/runs/r1')
  expect((await screen.findByText('Latency p50')).nextSibling).toHaveTextContent('Not available')
  expect(screen.getByText('Estimated app cost').nextSibling).toHaveTextContent('Not available')
  expect(within(row('^Regular expression')).getAllByRole('cell')[1]).toHaveTextContent('Not available')
  expect(row('^Regular expression')).toHaveTextContent('0 of 100')
})

test('refreshes until the run ends, then stops', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const replies = [run({ status: 'running', progress: progress(10) }), run({ status: 'running', progress: progress(60) }), run()]
  const api = setup(() => replies[Math.min(api.count('GET /runs/r1'), 3) - 1])
  open('/p/p1/runs/r1')
  expect(await screen.findByText('10 of 100 cases finished')).toBeVisible()
  await act(() => vi.advanceTimersByTimeAsync(2100))
  expect(await screen.findByText('60 of 100 cases finished')).toBeVisible()
  await act(() => vi.advanceTimersByTimeAsync(2100))
  expect(await screen.findByText('Completed', { selector: '.status' })).toBeVisible()
  expect(screen.queryByText(/cases finished/)).toBeNull()
  const casesAsked = api.count('GET /runs/r1/cases')
  await act(() => vi.advanceTimersByTimeAsync(10_000))
  expect(api.count('GET /runs/r1')).toBe(3)
  expect(api.count('GET /runs/r1/cases')).toBe(casesAsked)
  expect(casesAsked).toBe(3) // the list below follows the progress too
})

test('a failed run shows its reason and keeps partial results', async () => {
  setup(run(
    { status: 'failed', stop_reason: 'quota_exhausted', error: 'Daily limit of 20 requests reached', progress: progress(4, { total: 10, pending: 0, skipped: 6 }) },
    { cases_total: 10, dataset_cases: 10, succeeded: 4, skipped: 6, evaluators: { judge_correctness: metric(3, 1, { missing: 6 }) } },
  ))
  open('/p/p1/runs/r1')
  expect(await screen.findByText('Stopped early', { selector: '.status' })).toBeVisible()
  expect(screen.getByText(/daily limit for model calls was reached/i)).toBeVisible()
  expect(screen.getByText(/Daily limit of 20 requests reached/)).toBeVisible()
  expect(screen.getByText('Answered', { selector: 'dt' }).nextSibling).toHaveTextContent('4 of 10')
  expect(screen.getByText('Skipped', { selector: 'dt' }).nextSibling).toHaveTextContent('6')
  expect(row('^Correctness')).toHaveTextContent('3 of 4')
  expect(row('^Correctness')).toHaveTextContent('4 of 10')
})

test('app failures and evaluation errors have separate counts', async () => {
  setup(run({}, { succeeded: 97, app_failed: 3, evaluators: { judge_correctness: metric(90, 5, { errors: 2, missing: 3 }) } }))
  open('/p/p1/runs/r1')
  expect((await screen.findByText('App failures')).nextSibling).toHaveTextContent('3')
  const headings = screen.getAllByRole('columnheader').map((h) => h.textContent)
  const cells = [...row('^Correctness').children].map((c) => c.textContent)
  expect(cells[headings.indexOf('Evaluation errors')]).toBe('2')
  expect(cells[headings.indexOf('Not scored')]).toBe('3')
})

test('the mean score is shown for scored cases, and is missing when nothing was scored', async () => {
  setup(run({}, { evaluators: {
    retrieval_rank: metric(27, 46, { mean_score: 0.3264, not_applicable: 27 }),
    judge_context_relevance: metric(0, 0, { errors: 100 }),
  } }))
  open('/p/p1/runs/r1')
  await screen.findByRole('row', { name: /^Retrieval rank/ })
  const at = screen.getAllByRole('columnheader').map((h) => h.textContent).indexOf('Mean score')
  expect(row('^Retrieval rank').children[at]).toHaveTextContent('0.33')
  expect(row('^Context relevance').children[at]).toHaveTextContent('Not available')
})

test('says why cases failed, and each cause leads to its cases', async () => {
  const api = setup(run({}, { failed_cases: 61, causes: { retrieval_miss: 46, unsupported_claim: 35 } }), cases([FAILED], 46))
  const { user, at } = open('/p/p1/runs/r1')
  const why = within(await screen.findByRole('region', { name: 'Why cases failed' }))
  expect(why.getByText(/61 cases failed. One case can have several causes/)).toBeVisible()
  expect(why.getByRole('row', { name: /^Right document not found/ })).toHaveTextContent('46 of 61')
  await user.click(why.getByRole('link', { name: 'Right document not found' }))
  expect(at()).toBe('/p/p1/runs/r1?cause=retrieval_miss')
  await waitFor(() => expect(api.last('GET /runs/r1/cases')?.query.get('cause')).toBe('retrieval_miss'))
  expect(screen.getByLabelText('Cause')).toHaveValue('retrieval_miss')
})

test('a cause that is not known says why, and no failures means no section', async () => {
  setup(run({}, { failed_cases: 2, causes: { not_known: 2 } }))
  const { unmount } = open('/p/p1/runs/r1')
  expect(await screen.findByText(/No check of the search gave a result/)).toBeVisible()
  unmount()
  setup()
  open('/p/p1/runs/r1')
  await screen.findByRole('heading', { name: 'support-assistant v2' })
  expect(screen.queryByRole('heading', { name: 'Why cases failed' })).toBeNull()
})

test('a filter with no match keeps the totals', async () => {
  const api = setup(run(), cases([], 0))
  const { user, at } = open('/p/p1/runs/r1?tag=critical')
  expect(await screen.findByText('No cases match these filters')).toBeVisible()
  expect(screen.getByText('Showing 0 of 100')).toBeVisible()
  expect(row('^Correctness')).toHaveTextContent('48 of 100')
  expect(api.last('GET /runs/r1/cases')?.query.get('tag')).toBe('critical')
  await user.click(screen.getAllByRole('button', { name: 'Clear filters' })[0]!)
  expect(at()).toBe('/p/p1/runs/r1')
})

test('choosing an evaluator filters to its failures, and the address keeps the choice', async () => {
  const api = setup()
  const { user, at } = open('/p/p1/runs/r1')
  expect(await screen.findByLabelText('Result')).toBeDisabled()
  await user.selectOptions(screen.getByLabelText('Evaluator'), 'judge_correctness')
  expect(at()).toBe('/p/p1/runs/r1?evaluator=judge_correctness&result=fail')
  await waitFor(() => expect(api.last('GET /runs/r1/cases')?.query.get('result')).toBe('fail'))
  await user.selectOptions(screen.getByLabelText('Result'), 'missing')
  expect(at()).toContain('result=missing')
  await user.selectOptions(screen.getByLabelText('Evaluator'), '')
  expect(at()).toBe('/p/p1/runs/r1')
})

test('the failed count leads to those cases', async () => {
  setup()
  const scrolled = vi.spyOn(HTMLElement.prototype, 'scrollIntoView')
  const { user, at } = open('/p/p1/runs/r1')
  await user.click(await screen.findByRole('link', { name: '52 failed Correctness cases' }))
  expect(at()).toBe('/p/p1/runs/r1?evaluator=judge_correctness&result=fail')
  expect(screen.getByRole('heading', { name: 'Cases' })).toHaveFocus()
  expect(scrolled).toHaveBeenCalled()
})

test('a case row names what failed and what the app did', async () => {
  setup(run(), cases([
    FAILED,
    runCase('S010', { judge_correctness: 'pass', tool_arguments: 'pass' }),
    runCase('S011', {}, { status: 'app_failed', error_kind: 'timeout', latency_ms: null }),
    runCase('S012', { judge_correctness: 'error', tool_arguments: 'pass' }),
  ]))
  open('/p/p1/runs/r1')
  await screen.findByText('S009')
  expect(row('^S009')).toHaveTextContent('Failed: Correctness')
  expect(row('^S009')).toHaveTextContent('critical')
  expect(row('^S010')).toHaveTextContent('All passed')
  expect(row('^S011')).toHaveTextContent('App failed (timeout)')
  expect(row('^S011')).toHaveTextContent('Not scored: Correctness, Tool arguments')
  expect(row('^S011')).toHaveTextContent('Not available')
  expect(row('^S012')).toHaveTextContent('Evaluation error: Correctness')
})

test('more cases load on request', async () => {
  const api = setup(run(), (r: { query: URLSearchParams }) =>
    r.query.get('cursor') ? cases([runCase('S101', {})], 2) : cases([FAILED], 2, 100, 'next'))
  const { user } = open('/p/p1/runs/r1')
  expect(await screen.findByText('Showing 1 of 2 matching cases')).toBeVisible()
  await user.click(screen.getByRole('button', { name: 'Show more' }))
  expect(await screen.findByText('S101')).toBeVisible()
  expect(screen.getByText('S009')).toBeVisible()
  expect(api.last('GET /runs/r1/cases')?.query.get('cursor')).toBe('next')
})

test('results by tag show each tag with its own denominator', async () => {
  setup()
  const { user } = open('/p/p1/runs/r1')
  await user.click(await screen.findByText('Results by tag'))
  const table = screen.getByRole('table', { name: 'Results by tag' })
  const critical = within(table).getByRole('row', { name: /^critical/ })
  expect(critical).toHaveTextContent('0 of 9')
  expect(critical).toHaveTextContent('Not applicable')
})

test('a run queued for over a minute says the worker may not be running', async () => {
  const queued = { status: 'queued', started_at: null, finished_at: null, progress: progress(0) }
  setup(run({ ...queued, created_at: new Date(Date.now() - 61_000).toISOString() }))
  open('/p/p1/runs/r1')
  expect(await screen.findByText(/worker may not be running/)).toBeVisible()
})

test('a run queued just now does not warn', async () => {
  setup(run({ status: 'queued', created_at: new Date().toISOString(), progress: progress(0) }))
  open('/p/p1/runs/r1')
  expect(await screen.findByText('Queued', { selector: '.status' })).toBeVisible()
  expect(screen.queryByText(/worker may not be running/)).toBeNull()
})

test('cancel asks first and then shows Cancelling', async () => {
  const running = run({ status: 'running', progress: progress(10) })
  const api = setup(running)
  api.set('POST /runs/r1/cancel', () => {
    api.set('GET /runs/r1', { ...running, cancel_requested: true })
    return { ...running, cancel_requested: true }
  })
  const { user } = open('/p/p1/runs/r1')
  await user.click(await screen.findByRole('button', { name: 'Cancel run' }))
  expect(api.count('POST /runs/r1/cancel')).toBe(0)
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel run' }))
  expect(await screen.findByText('Cancelling')).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Cancel run' })).toBeNull()
})

test.each([
  ['a read-only key', { ...KEY_SESSION, scopes: ['read'] }],
  ['an archived project', { ...KEY_SESSION, project: { ...PROJECT, archived_at: '2026-12-02T00:00:00Z' } }],
])('%s cannot cancel', async (_, session) => {
  setup(run({ status: 'running', progress: progress(10) }), cases([]), session)
  open('/p/p1/runs/r1')
  await screen.findByText('Running', { selector: '.status' })
  expect(screen.queryByRole('button', { name: 'Cancel run' })).toBeNull()
})

test('a run that is not there says so', async () => {
  setup(problem(404, 'Run not found', 'not_found'), problem(404, 'Run not found', 'not_found'))
  open('/p/p1/runs/r1')
  expect(await screen.findByRole('heading', { name: 'Run not found' })).toBeVisible()
})

test('a run limited to some cases says how many the dataset has', async () => {
  setup(run({}, { cases_total: 10, dataset_cases: 100 }))
  open('/p/p1/runs/r1')
  expect(await screen.findByText(/ran 10 of the dataset's 100 cases/)).toBeVisible()
})

test('an app that reports no tokens is not shown as using none', async () => {
  setup(run({}, { input_tokens: null, output_tokens: null, judge_cost_usd: null }))
  open('/p/p1/runs/r1')
  await waitFor(() => expect(screen.getByText('Tokens in / out').nextSibling).toHaveTextContent(/^Not available$/))
  expect(screen.getByText('Estimated judge cost').nextSibling).toHaveTextContent(/^Not available$/)
})

test('overrides show beside the pass rate, which stays', async () => {
  setup(run({}, { evaluators: { judge_correctness: metric(48, 52, { overridden: 2, pass_rate_with_overrides: 0.5 }), regex: metric(1, 0) } }))
  open('/p/p1/runs/r1')
  await screen.findByRole('heading', { name: 'support-assistant v2' })
  expect(row('^Correctness')).toHaveTextContent('48%')
  expect(row('^Correctness')).toHaveTextContent('50% with 2 overrides')
  expect(screen.getByText(/The release gate uses the original results/)).toBeVisible()
  expect(row('^Regular expression')).not.toHaveTextContent('override')
})

test.each(['gate', 'cases'])('a link to #%s goes there once the page has loaded', async (part) => {
  const scrolled = vi.spyOn(HTMLElement.prototype, 'scrollIntoView')
  setup()
  open(`/p/p1/runs/r1#${part}`)
  await waitFor(() => expect(scrolled.mock.contexts.map((x) => (x as HTMLElement).id)).toEqual([part]))
})
