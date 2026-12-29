import { screen, waitFor, within } from '@testing-library/react'
import type { Schema } from '../api/client'
import { KEY_SESSION, cases, comparison, metricDelta, page, regression, run, runItem } from '../test/data'
import { fakeApi, open, problem } from '../test/render'

const named = (id: string, name: string, more: object = {}) => {
  const base = run()
  return run({ id, provenance: { ...base.provenance, config: { ...(base.provenance.config as object), name } }, ...more })
}
const items = [
  runItem('r0', { config: { name: 'good', version: 1 } }),
  runItem('r1', { config: { name: 'weak', version: 2 } }),
  runItem('r9', { config: { name: 'elsewhere', version: 1 }, dataset_version_id: 'v2', dataset: { name: 'support', version: 2 } }),
]
const setup = (reply: Schema<'Comparison'> = comparison(), more: Record<string, unknown> = {}) =>
  fakeApi({
    'GET /session': KEY_SESSION,
    'GET /runs': (r: { query: URLSearchParams }) => {
      const version = r.query.get('dataset_version_id')
      return page(...items.filter((i) => !version || i.dataset_version_id === version))
    },
    'GET /runs/r0': named('r0', 'good'),
    'GET /runs/r1': named('r1', 'weak'),
    'GET /runs/r9': named('r9', 'elsewhere', { dataset_version_id: 'v2', provenance: { config: { name: 'elsewhere', version: 1 }, dataset: { name: 'support', version: 2, split: 'holdout' } } }),
    'GET /comparisons': reply,
    'GET /runs/r1/gate-results': page(),
    'GET /runs/r1/cases': cases([]),
    ...more,
  })
const URL = '/p/p1/compare?baseline=r0&candidate=r1'
const row = (name: string) => screen.getByRole('row', { name: new RegExp(name) })
const choices = (label: string) => within(screen.getByLabelText(label)).getAllByRole('option').map((o) => o.textContent)

test('shows the change with denominators, interval, verdict and counts', async () => {
  const api = setup()
  open(URL)
  expect(await screen.findByText('Regressed')).toBeVisible()
  expect(row('^Correctness')).toHaveTextContent('99 of 100')
  expect(row('^Correctness')).toHaveTextContent('48 of 100')
  expect(row('^Correctness')).toHaveTextContent('-51 points')
  expect(row('^Correctness')).toHaveTextContent('-60 to -41')
  expect(row('^Correctness')).toHaveTextContent('0 better, 51 worse, 49 same')
  expect(screen.getByText('Cases compared').nextSibling).toHaveTextContent('100')
  expect(screen.getByText('Latency p95').nextSibling).toHaveTextContent('1.05 times the baseline')
  expect(screen.getByText('Simulated')).toBeVisible()
  expect(api.last('GET /comparisons')?.query.toString()).toBe('baseline=r0&candidate=r1')
})

test('inconclusive is neutral and explains why', async () => {
  setup(comparison({ metrics: [metricDelta('regex', { verdict: 'inconclusive', delta: 0.01, ci_low: -0.02, ci_high: 0.04, note: 'The 95% interval includes zero' })] }))
  open(URL)
  expect(await screen.findByText('Inconclusive')).toHaveClass('status-quiet')
  expect(screen.getByText('The 95% interval includes zero')).toBeVisible()
})

test('cases left out are counted and listed with the reason', async () => {
  setup(comparison({ paired_cases: 98, excluded: [{ case_id: 'S001', reason: 'app_failed in candidate' }, { case_id: 'S002', reason: 'only in baseline' }] }))
  const { user } = open(URL)
  expect((await screen.findByText('Left out')).nextSibling).toHaveTextContent('2')
  await user.click(screen.getByText('Cases left out'))
  expect(row('^S001')).toHaveTextContent('App failed in the candidate')
  expect(row('^S002')).toHaveTextContent('Only in the baseline')
})

test('regressions keep the API order, critical first, and each links to its case', async () => {
  setup(comparison({ regressions: [regression('S050', { critical: true }), regression('S001', { evaluator: 'app', rationale: 'The app failed: timeout' })] }))
  open(URL)
  const table = await screen.findByRole('region', { name: 'Cases that got worse' })
  const rows = within(table).getAllByRole('row').slice(1)
  expect(rows[0]).toHaveTextContent(/^S050.*critical.*Correctness.*Worse in S050/)
  expect(rows[1]).toHaveTextContent(/^S001.*The app.*The app failed: timeout/)
  expect(within(rows[0]!).getByRole('link', { name: 'S050' })).toHaveAttribute('href', '/p/p1/runs/r1/cases/c-S050')
  expect(within(rows[0]!).getByRole('link', { name: 'Baseline answer for S050' })).toHaveAttribute('href', '/p/p1/runs/r0/cases/b-S050')
})

test('a long list of regressions opens on request', async () => {
  setup(comparison({ regressions: Array.from({ length: 60 }, (_, i) => regression(`C${i}`)) }))
  const { user } = open(URL)
  await user.click(await screen.findByRole('button', { name: 'Show all 60' }))
  expect(screen.getByRole('link', { name: 'C59' })).toBeVisible()
})

test('nothing worse says so', async () => {
  setup()
  open(URL)
  expect(await screen.findByText('No case that passed before fails now.')).toBeVisible()
})

test('different dataset versions: explains and offers comparable runs', async () => {
  const api = setup()
  const { user, at } = open('/p/p1/compare?baseline=r0&candidate=r9')
  expect(await screen.findByText(/support v1.*support v2.*cannot be compared/)).toBeVisible()
  expect(api.count('GET /comparisons')).toBe(0)
  await user.click(await screen.findByRole('link', { name: /^weak v2/ }))
  expect(at()).toBe(URL)
  expect(await screen.findByText('Regressed')).toBeVisible()
})

test('no shared cases shows Not available, not 0 points', async () => {
  setup(comparison({ paired_cases: 0, p95_ratio: null, metrics: [metricDelta('judge_correctness', {
    pairs: 0, baseline: null, candidate: null, delta: null, ci_low: null, ci_high: null, losses: 0, ties: 0, verdict: 'unavailable', note: 'No case was scored in both runs' })] }))
  open(URL)
  expect(await screen.findByText('Unavailable')).toHaveClass('status-warn')
  expect(row('^Correctness')).toHaveTextContent('Not available')
  expect(row('^Correctness')).not.toHaveTextContent(/0 points|0 better/)
  expect(screen.getByText('No case was scored in both runs')).toBeVisible()
  expect(screen.getByText('Latency p95').nextSibling).toHaveTextContent('Not available')
})

test('the candidate list offers only other runs of the same dataset version', async () => {
  setup()
  const { user, at } = open('/p/p1/compare')
  await waitFor(() => expect(choices('Baseline')).toHaveLength(4))
  expect(screen.getByLabelText('Candidate')).toBeDisabled()
  await user.selectOptions(screen.getByLabelText('Baseline'), 'r0')
  await waitFor(() => expect(choices('Candidate')).toEqual(['Choose a run', expect.stringContaining('weak v2')]))
  await user.selectOptions(screen.getByLabelText('Candidate'), 'r1')
  expect(at()).toBe(URL)
})

test('coming from a run, the baseline list offers what it can be compared with', async () => {
  setup()
  const { user, at } = open('/p/p1/runs/r1')
  await user.click(await screen.findByRole('link', { name: 'Compare with another run' }))
  expect(at()).toBe('/p/p1/compare?candidate=r1')
  await waitFor(() => expect(choices('Baseline')).toEqual(['Choose a run', expect.stringContaining('good v1')]))
})

test('a run still going is waited for, and one that stopped early is pointed out', async () => {
  const progress = { total: 100, pending: 60, running: 0, succeeded: 40, app_failed: 0, skipped: 0 }
  const api = setup(comparison(), { 'GET /runs/r1': named('r1', 'weak', { status: 'running', progress }) })
  const { unmount } = open(URL)
  expect(await screen.findByText(/weak v2 has not finished/)).toBeVisible()
  expect(api.count('GET /comparisons')).toBe(0)
  unmount()
  setup(comparison(), { 'GET /runs/r0': named('r0', 'good', { status: 'failed', stop_reason: 'quota_exhausted' }) })
  open(URL)
  expect(await screen.findByText(/good v2 did not complete/)).toBeVisible()
})

test('different dataset versions: only finished runs are offered, and a failed list is not called empty', async () => {
  const list = page(items[0]!, runItem('r2', { status: 'running', config: { name: 'unfinished', version: 1 } }), items[1]!)
  const api = setup(comparison(), { 'GET /runs': list })
  const { unmount } = open('/p/p1/compare?baseline=r0&candidate=r9')
  expect(await screen.findByRole('link', { name: /^weak v2/ })).toBeVisible()
  expect(screen.queryByRole('link', { name: /^unfinished/ })).toBeNull()
  unmount()
  api.set('GET /runs', problem(500, 'Database is busy'))
  open('/p/p1/compare?baseline=r0&candidate=r9')
  await screen.findByText(/cannot be compared/)
  expect(await screen.findByRole('alert')).toHaveTextContent('Database is busy')
  expect(screen.queryByText(/No other run has used/)).toBeNull()
})
