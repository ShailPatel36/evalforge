import { screen, waitFor, within } from '@testing-library/react'
import { vi } from 'vitest'
import { KEY_SESSION, POLICY_BODY, PROJECT, cases, gateResult, page, run, runItem, versioned } from '../test/data'
import { fakeApi, open, problem } from '../test/render'

const strict = versioned('pol1', 'support-release', 2, POLICY_BODY)
const simple = versioned('pol2', 'simple', 1, { ...POLICY_BODY, name: 'simple', max_regression_points: null, max_p95_ratio: null })
const setup = (results: unknown = page(gateResult()), more: Record<string, unknown> = {}) =>
  fakeApi({
    'GET /session': KEY_SESSION,
    'GET /runs': page(runItem('r0', { config: { name: 'good', version: 1 } }), runItem('r1')),
    'GET /runs/r0': run({ id: 'r0', provenance: { ...run().provenance, config: { name: 'good', version: 1 } } }),
    'GET /runs/r1': run(),
    'GET /runs/r1/cases': cases([]),
    'GET /runs/r1/gate-results': results,
    'GET /gate-policies': page(strict, simple),
    'GET /gate-policies/pol1': strict,
    'GET /gate-policies/pol2': simple,
    ...more,
  })
const gate = async () => within(await screen.findByRole('region', { name: 'Release gate' }))
const checks = async () => within(await (await gate()).findByRole('table')).getAllByRole('row').slice(1)

test('every check shows actual, limit and reason, failed ones first', async () => {
  setup()
  open('/p/p1/runs/r1')
  const rows = (await checks()).map((r) => r.textContent)
  expect(rows).toHaveLength(6)
  expect(rows[0]).toMatch(/Correctness: pass rate.*Failed.*48%.*85%.*Needs at least 85%/)
  expect(rows[1]).toMatch(/App cost per case.*Not available.*\$0\.001/)
  expect(rows[2]).toMatch(/Correctness: change from the baseline.*-51 points.*-3 points.*No more than 3 points lower/)
  expect(rows[3]).toMatch(/Critical cases.*2.*0.*Did not pass: S009, S015/)
  expect(rows[4]).toMatch(/Run finished.*Passed/)
  expect(rows[5]).toMatch(/Latency p95.*1\.06 times the baseline.*1\.2 times the baseline/)
})

test('unavailable is shown as blocking, not as a warning', async () => {
  setup()
  open('/p/p1/runs/r1')
  await checks()
  expect((await gate()).getByText('Unknown, so it blocks')).toHaveClass('status-bad')
  expect((await gate()).getByText('Gate blocked')).toBeVisible()
  expect((await gate()).getByText('4 of 6 checks block this release.')).toBeVisible()
})

test('a decision names its policy version, dataset version and both configs', async () => {
  setup()
  open('/p/p1/runs/r1')
  const panel = await gate()
  await waitFor(() => expect(panel.getByText('Policy').nextSibling).toHaveTextContent('support-release v2'))
  expect(panel.getByText('Dataset').nextSibling).toHaveTextContent('support v1')
  expect(panel.getByText('Candidate').nextSibling).toHaveTextContent('support-assistant v2')
  await waitFor(() => expect(panel.getByText('Baseline').nextSibling).toHaveTextContent('good v1'))
  expect(panel.getByText('Simulated')).toBeVisible()
})

test('earlier decisions stay readable', async () => {
  setup(page(gateResult({ id: 'g2', passed: true, checks: [], policy_id: 'pol2', baseline_run_id: null, created_at: '2026-12-02T11:00:00Z' }), gateResult()))
  const { user } = open('/p/p1/runs/r1')
  const panel = await gate()
  expect(await panel.findByText('Gate passed')).toBeVisible()
  expect(panel.getByText('Baseline').nextSibling).toHaveTextContent('None')
  await user.selectOptions(panel.getByLabelText('Decision'), 'g1')
  expect(await panel.findByText('Gate blocked')).toBeVisible()
})

test('a rule that needs a baseline asks for one before running', async () => {
  const api = setup(page())
  api.set('POST /runs/r1/gate', () => {
    api.set('GET /runs/r1/gate-results', page(gateResult()))
    return gateResult()
  })
  const { user } = open('/p/p1/runs/r1')
  await user.click(await screen.findByRole('button', { name: 'Check the gate' }))
  const dialog = within(screen.getByRole('dialog'))
  await user.selectOptions(await dialog.findByLabelText('Policy'), await dialog.findByRole('option', { name: 'support-release v2' }))
  await user.click(dialog.getByRole('button', { name: 'Check the gate' }))
  expect(dialog.getByText('This policy limits how much worse a run may be, so choose the run to compare it with.')).toBeVisible()
  expect(api.count('POST /runs/r1/gate')).toBe(0)
  await user.selectOptions(dialog.getByLabelText('Baseline'), await dialog.findByRole('option', { name: /^good v1/ }))
  await user.click(dialog.getByRole('button', { name: 'Check the gate' }))
  expect(api.last('POST /runs/r1/gate')?.body).toEqual({ policy_id: 'pol1', baseline_run_id: 'r0' })
  expect(await screen.findByText('Gate blocked')).toBeVisible()
  expect(screen.queryByRole('dialog')).toBeNull()
})

test('a policy without baseline rules runs without one', async () => {
  const api = setup(page(), { 'POST /runs/r1/gate': gateResult({ policy_id: 'pol2', baseline_run_id: null }) })
  const { user } = open('/p/p1/runs/r1')
  await user.click(await screen.findByRole('button', { name: 'Check the gate' }))
  const dialog = within(screen.getByRole('dialog'))
  await user.selectOptions(await dialog.findByLabelText('Policy'), await dialog.findByRole('option', { name: 'simple v1' }))
  await user.click(dialog.getByRole('button', { name: 'Check the gate' }))
  await waitFor(() => expect(api.last('POST /runs/r1/gate')?.body).toEqual({ policy_id: 'pol2', baseline_run_id: null }))
})

test('no policy yet leads to making one; a read-only key cannot check', async () => {
  setup(page(), { 'GET /gate-policies': page() })
  const { user, unmount } = open('/p/p1/runs/r1')
  await user.click(await screen.findByRole('button', { name: 'Check the gate' }))
  expect(await screen.findByRole('link', { name: 'Create a policy' })).toHaveAttribute('href', '/p/p1/policies/new')
  unmount()
  setup(page(), { 'GET /session': { ...KEY_SESSION, project: PROJECT, scopes: ['read'] } })
  open('/p/p1/runs/r1')
  expect(await (await gate()).findByText('This run has not been checked against a release policy.')).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Check the gate' })).toBeNull()
})

test('export downloads the run with the decision on screen', async () => {
  const save = vi.fn()
  vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: vi.fn(() => 'blob:x'), revokeObjectURL: vi.fn() }))
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) { save(this.download) })
  const api = setup(undefined, {
    'GET /runs/r1/export': () => new Response('# Report', { headers: { 'Content-Disposition': 'attachment; filename="run-r1.md"' } }),
  })
  const { user } = open('/p/p1/runs/r1')
  await checks()
  await user.click(screen.getByText('Export'))
  await user.click(screen.getByRole('button', { name: 'Markdown' }))
  await waitFor(() => expect(save).toHaveBeenCalledWith('run-r1.md'))
  expect(api.last('GET /runs/r1/export')?.query.toString()).toBe('format=markdown&gate_result_id=g1')
  api.set('GET /runs/r1/export', problem(500, 'Database is busy'))
  await user.click(screen.getByText('Export'))
  await user.click(screen.getByRole('button', { name: 'CSV' }))
  expect(await screen.findByText('Database is busy')).toBeVisible()
})

test('a number that misses its limit never looks equal to it', async () => {
  setup(page(gateResult({ checks: [
    { name: 'min_pass_rate:tool_arguments', status: 'fail', actual: 22 / 27, limit: 0.815, reason: '0.814815, needs at least 0.815' },
    { name: 'min_pass_rate:judge_correctness', status: 'pass', actual: 0.97549, limit: 0.9751, reason: '0.97549, needs at least 0.9751' },
    { name: 'max_avg_cost_usd', status: 'fail', actual: 0.1249, limit: 0.1234, reason: '0.1249, needs at most 0.1234' },
    { name: 'max_p95_ratio', status: 'fail', actual: 1.2004, limit: 1.2, reason: '1.2004, needs at most 1.2' },
    { name: 'min_coverage:judge_correctness', status: 'pass', actual: 0.95, limit: 0.95, reason: '0.95, needs at least 0.95' },
  ] })))
  open('/p/p1/runs/r1')
  const shown = (await checks()).map((r) => within(r).getAllByRole('cell').slice(1).map((c) => c.textContent))
  expect(shown).toEqual([
    ['81.48%', '81.5%', 'Needs at least 81.5%'],
    ['$0.125', '$0.1234', 'Needs at most $0.1234'],
    ['1.2004 times the baseline', '1.2 times the baseline', 'Needs at most 1.2 times the baseline'],
    ['97.55%', '97.51%', 'Needs at least 97.51%'],
    ['95%', '95%', 'Needs at least 95%'],
  ])
})
