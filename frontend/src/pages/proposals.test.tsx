import { screen, waitFor, within } from '@testing-library/react'
import { KEY_SESSION, caseDetail, datasetVersion, page, proposal, run, testCase, trace } from '../test/data'
import { fakeApi, open, problem } from '../test/render'

const BASE = '/p/p1/datasets/proposals'
const support = (...versions: ReturnType<typeof datasetVersion>[]) => ({ id: 'd1', name: 'support', created_at: '2026-12-01T09:00:00Z', versions })
const V1 = datasetVersion('v1', 1, { status: 'published' })
const V2 = datasetVersion('v2', 2)
const setup = (more: Record<string, unknown> = {}) => fakeApi({
  'GET /session': KEY_SESSION,
  'GET /traces/t1': trace(),
  'GET /traces/t1/case-draft': { case: testCase('case-3fa9c1', { expected_output: null, tags: [] }), dataset_id: null },
  'GET /datasets': page({ ...support(V1, V2), id: 'd0', name: 'agent' }, support(V1, V2)),
  'GET /case-proposals': page(proposal()),
  'GET /case-proposals/cp1': proposal(),
  ...more,
})
beforeEach(() => localStorage.clear())
const press = (name: string) => screen.getByRole('button', { name })

// --- proposing

test('a trace becomes a proposal, with the draft filled in and the expected answer left to the person', async () => {
  const api = setup({ 'POST /case-proposals': proposal() })
  const { user, at } = open('/p/p1/traces/t1')
  await user.click(await screen.findByRole('link', { name: 'Make this a test case' }))
  expect(await screen.findByLabelText('Question')).toHaveValue('Question case-3fa9c1')
  expect(screen.getByLabelText('Expected answer')).toHaveValue('')
  await user.click(press('Propose this case'))
  expect(screen.getByLabelText('Dataset')).toHaveAccessibleDescription(/Choose a dataset/)
  expect(screen.getByLabelText('Your name')).toHaveAccessibleDescription(/Enter your name/)
  expect(api.count('POST /case-proposals')).toBe(0)
  await user.selectOptions(screen.getByLabelText('Dataset'), 'support')
  await user.type(screen.getByLabelText('Expected answer'), 'Within 30 days.')
  await user.type(screen.getByLabelText('Why it is worth testing'), 'Promises too much')
  await user.type(screen.getByLabelText('Your name'), 'Ann')
  await user.click(press('Propose this case'))
  await waitFor(() => expect(at()).toBe(`${BASE}/cp1`))
  expect(api.last('POST /case-proposals')!.body).toEqual({
    trace_id: 't1', dataset_id: 'd1', note: 'Promises too much', proposed_by: 'Ann',
    case: testCase('case-3fa9c1', { expected_output: 'Within 30 days.', tags: [] }),
  })
  expect(localStorage.getItem('evalforge-my-name')).toBe('Ann')
})

test('a failed case leads there too, with its own dataset chosen', async () => {
  setup({
    'GET /runs/r1': run(), 'GET /runs/r1/cases': { items: [], next_cursor: null, matched: 0, total: 0 },
    'GET /run-cases/rc1': caseDetail({ causes: [{ kind: 'wrong_answer', evaluator: 'judge_correctness', reason: 'No' }] }),
    'GET /traces/t1/case-draft': { case: testCase('S015-3fa9c1'), dataset_id: 'd1' },
  })
  const { user } = open('/p/p1/runs/r1/cases/rc1')
  await user.click(await screen.findByRole('link', { name: 'Make this a test case' }))
  expect(await screen.findByLabelText('Dataset')).toHaveDisplayValue('support')
  expect(screen.getByLabelText('Expected answer')).toHaveValue('Answer S015-3fa9c1')
})

test('a case that passed offers no such link', async () => {
  setup({ 'GET /runs/r1': run(), 'GET /runs/r1/cases': { items: [], next_cursor: null, matched: 0, total: 0 }, 'GET /run-cases/rc1': caseDetail({ results: [] }) })
  open('/p/p1/runs/r1/cases/rc1')
  expect(await screen.findByRole('heading', { name: 'Case S015' })).toBeVisible()
  expect(screen.queryByRole('link', { name: 'Make this a test case' })).toBeNull()
})

test('a refused field is named beside it, and nothing typed is lost', async () => {
  setup({ 'POST /case-proposals': problem(422, 'Remove it', 'invalid_input', [{ field: 'case.metadata', message: 'This looks like a password or a key' }]) })
  const { user } = open('/p/p1/traces/t1/propose')
  await user.selectOptions(await screen.findByLabelText('Dataset'), 'support')
  await user.type(screen.getByLabelText('Your name'), 'Ann')
  await user.click(press('Propose this case'))
  await waitFor(() => expect(screen.getByLabelText('Metadata')).toHaveAccessibleDescription(/looks like a password/))
  expect(screen.getByLabelText('Your name')).toHaveValue('Ann')
})

test('a trace without a question says so', async () => {
  setup({ 'GET /traces/t1/case-draft': problem(422, 'This trace recorded no input, so there is no question to test', 'invalid_input') })
  open('/p/p1/traces/t1/propose')
  expect(await screen.findByText(/recorded no input/)).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Propose this case' })).toBeNull()
})

// --- deciding

test('the list opens on what still needs a decision', async () => {
  const api = setup()
  const { user, at } = open('/p/p1/datasets')
  await user.click(await screen.findByRole('link', { name: 'Proposed cases' }))
  const row = await screen.findByRole('row', { name: /case-3fa9c1/ })
  expect(row).toHaveTextContent('Waiting for a decision')
  expect(row).toHaveTextContent('support')
  expect(api.last('GET /case-proposals')!.query.get('status')).toBe('proposed')
  await user.selectOptions(screen.getByLabelText('Status'), 'All')
  await waitFor(() => expect(api.last('GET /case-proposals')!.query.get('status')).toBeNull())
  expect(at()).toBe(`${BASE}?status=all`)
})

test('approving adds the case to the chosen draft', async () => {
  const api = setup({ 'POST /case-proposals/cp1/approve': proposal({ status: 'approved', decided_by: 'Bo', decided_at: '2026-12-02T10:00:00Z', version_id: 'v2', version_number: 2 }) })
  const { user } = open(`${BASE}/cp1`)
  expect(await screen.findByText('Question case-3fa9c1')).toBeVisible()
  expect(screen.getByRole('link', { name: 'Open the trace' })).toHaveAttribute('href', expect.stringMatching(/\/p\/p1\/traces\/t1$/))
  const choice = await screen.findByLabelText('Add it to')
  expect(within(choice).getAllByRole('option').map((o) => o.textContent)).toEqual(['support v2']) // drafts of this dataset only
  await user.click(press('Approve'))
  expect(screen.getByLabelText('Your name')).toHaveAccessibleDescription(/Enter your name/)
  await user.type(screen.getByLabelText('Your name'), 'Bo')
  await user.click(press('Approve'))
  expect(await screen.findByText(/Approved by Bo/)).toBeVisible()
  expect(api.last('POST /case-proposals/cp1/approve')!.body).toEqual({ version_id: 'v2', decided_by: 'Bo' })
  expect(screen.getByRole('link', { name: 'support v2' })).toHaveAttribute('href', expect.stringMatching(/versions\/v2$/))
  expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull()
})

test('without a draft it offers to make one', async () => {
  const api = setup({ 'GET /datasets': page(support(V1)) })
  api.set('POST /dataset-versions/v1/clone', () => { api.set('GET /datasets', page(support(V1, V2))); return V2 })
  const { user } = open(`${BASE}/cp1`)
  expect(await screen.findByText(/support has no draft/)).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull()
  await user.click(press('Clone support v1 to a new draft'))
  expect(await screen.findByLabelText('Add it to')).toHaveDisplayValue('support v2')
})

test('rejecting needs a reason', async () => {
  const api = setup({ 'POST /case-proposals/cp1/reject': proposal({ status: 'rejected', decided_by: 'Bo', decided_at: '2026-12-02T10:00:00Z', decision_note: 'We have it' }) })
  const { user } = open(`${BASE}/cp1`)
  await user.type(await screen.findByLabelText('Your name'), 'Bo')
  await user.click(press('Reject'))
  const dialog = within(screen.getByRole('dialog', { name: 'Reject this case?' }))
  await user.click(dialog.getByRole('button', { name: 'Reject' }))
  expect(dialog.getByLabelText('Reason')).toHaveAccessibleDescription(/Give the reason/)
  await user.type(dialog.getByLabelText('Reason'), 'We have it')
  await user.click(dialog.getByRole('button', { name: 'Reject' }))
  expect(await screen.findByText(/Rejected by Bo/)).toBeVisible()
  expect(screen.getByText('We have it')).toBeVisible()
  expect(api.last('POST /case-proposals/cp1/reject')!.body).toEqual({ decided_by: 'Bo', decision_note: 'We have it' })
})

test('a refused approval explains itself and stays open', async () => {
  setup({ 'POST /case-proposals/cp1/approve': problem(409, "Case 'case-3fa9c1' already exists in this version") })
  const { user } = open(`${BASE}/cp1`)
  await user.type(await screen.findByLabelText('Your name'), 'Bo')
  await user.click(press('Approve'))
  expect(await screen.findByText(/already exists in this version/)).toBeVisible()
  expect(press('Approve')).toBeEnabled()
})

test('a read-only key can look, and cannot propose or decide', async () => {
  setup({ 'GET /session': { ...KEY_SESSION, scopes: ['read'] } })
  const { unmount } = open(`${BASE}/cp1`)
  expect(await screen.findByText('Question case-3fa9c1')).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull()
  unmount()
  open('/p/p1/traces/t1')
  expect(await screen.findByRole('heading', { name: 'answer question' })).toBeVisible()
  expect(screen.queryByRole('link', { name: 'Make this a test case' })).toBeNull()
})

test('a case in a dataset shows the trace it was made from', async () => {
  setup({
    'GET /dataset-versions/v2': { ...V2, dataset_name: 'support' },
    'GET /dataset-versions/v2/cases': { items: [testCase('S001'), testCase('case-3fa9c1')], next_cursor: null, matched: 2, total: 2, lineage: { 'case-3fa9c1': 't1' } },
  })
  open('/p/p1/datasets/versions/v2')
  const row = await screen.findByRole('row', { name: /case-3fa9c1/ })
  expect(within(row).getByRole('link', { name: 'Made from a trace' })).toHaveAttribute('href', expect.stringMatching(/\/traces\/t1$/))
  expect(within(screen.getByRole('row', { name: /S001/ })).queryByRole('link', { name: 'Made from a trace' })).toBeNull()
})
