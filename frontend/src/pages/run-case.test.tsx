import { screen, waitFor, within } from '@testing-library/react'
import { vi } from 'vitest'
import { KEY_SESSION, caseDetail, cases, page, result, run, runCase, trace } from '../test/data'
import { fakeApi, open, problem } from '../test/render'

const LIST = cases(['S013', 'S015', 'S021'].map((id) => runCase(id, { judge_correctness: 'fail' })), 3)
const setup = (detail: unknown = caseDetail(), list: unknown = LIST) =>
  fakeApi({
    'GET /session': KEY_SESSION,
    'GET /runs/r1': run(),
    'GET /runs/r1/cases': list,
    'GET /runs/r1/gate-results': page(),
    'GET /run-cases/rc-S015': detail,
    'GET /traces/t1': trace(),
  })
const URL = '/p/p1/runs/r1/cases/rc-S015'
const section = (name: string) => within(screen.getByRole('region', { name }))
const row = (name: string) => screen.getByRole('row', { name: new RegExp(name) })

test('shows input, expected and actual output, documents, tool calls and every score reason', async () => {
  setup(caseDetail({
    response: {
      retrieved: [{ doc_id: 'returns-policy', text: 'Returns take 30 days.', rank: 1, score: 0.83 }],
      tool_calls: [
        { name: 'lookup_order', arguments: { order_id: 'ORD-1002' }, result: { status: 'delivered' }, error: null },
        { name: 'send_mail', arguments: {}, result: null, error: 'Mail server is down' },
      ],
    },
    results: [result('judge_correctness', 'fail', { rationale: 'The answer is missing' }), result('required_terms', 'pass'), result('regex', 'error', { rationale: 'Bad pattern' })],
  }, { expected_tool_calls: [{ name: 'lookup_order', arguments: { order_id: 'ORD-1001' } }] }))
  open(URL)
  expect(await screen.findByRole('heading', { name: 'Case S015', level: 1 })).toBeVisible()
  expect(section('Question').getByText('Can the money go to a different card?')).toBeVisible()
  expect(section('Expected answer').getByText(/original payment method/)).toBeVisible()
  expect(section("The app's answer").getByText('Sorry, I could not find that.')).toBeVisible()
  expect(section('Documents the app found').getByText('returns-policy')).toBeVisible()
  expect(section('Documents the app found').getByText('Returns take 30 days.')).toBeVisible()
  expect(section('Documents that hold the answer').getByText('refund-timing')).toBeVisible()
  expect(section('Expected tool calls').getByText(/ORD-1001/)).toBeVisible()
  expect(section('Tool calls the app made').getByText(/ORD-1002/)).toBeVisible()
  expect(section('Tool calls the app made').getByText(/delivered/)).toBeVisible()
  expect(section('Tool calls the app made').getByText(/Mail server is down/)).toBeVisible()
  expect(row('^Correctness')).toHaveTextContent('The answer is missing')
  expect(row('^Correctness')).toHaveTextContent('Failed')
  expect(row('^Required terms')).toHaveTextContent('Reason for required_terms')
  expect(row('^Regular expression')).toHaveTextContent('Evaluation error')
  expect(row('^Regular expression')).toHaveTextContent('Not available') // the score, never 0
  expect(await screen.findByRole('row', { name: /^search help articles/ })).toBeVisible()
})

test('names each cause of the failure and leads to where it shows', async () => {
  setup(caseDetail({
    response: { retrieved: [], tool_calls: [{ name: 'lookup_order', arguments: {} }] },
    results: ['judge_correctness', 'judge_groundedness', 'retrieval_recall', 'tool_arguments'].map((n) => result(n, 'fail')),
    causes: [
      { kind: 'retrieval_miss', evaluator: 'retrieval_recall', reason: 'Not found: refund-timing' },
      { kind: 'unsupported_claim', evaluator: 'judge_groundedness', reason: 'Not in the context: lifetime' },
      { kind: 'wrong_tool_use', evaluator: 'tool_arguments', reason: '1 of 1 expected calls missing' },
    ],
  }))
  const { container } = open(URL)
  const why = within(await screen.findByRole('region', { name: 'Why it failed' }))
  expect(why.getByText('Right document not found')).toBeVisible()
  expect(why.getByText('Not found: refund-timing')).toBeVisible()
  for (const [name, target] of [['See the documents', 'documents'], ['See the score', 'score-judge_groundedness'], ['See the tool calls', 'tool-calls']] as const) {
    expect(why.getByRole('link', { name })).toHaveAttribute('href', `#${target}`)
    expect(container.querySelector(`#${target}`)).not.toBeNull()
  }
})

test('a case that did not fail has no such section', async () => {
  setup(caseDetail({ results: [result('judge_correctness', 'pass')] }))
  open(URL)
  await screen.findByRole('heading', { name: 'Case S015' })
  expect(screen.queryByRole('heading', { name: 'Why it failed' })).toBeNull()
})

test('says what is not there instead of leaving a gap', async () => {
  setup(caseDetail({ trace_id: null, response: null, latency_ms: null, app_cost_usd: null }, { expected_output: null, reference_context: [] }))
  open(URL)
  expect(await screen.findByText('The app found no documents.')).toBeVisible()
  expect(screen.getByText('The app called no tools.')).toBeVisible()
  expect(screen.getByText('This case has no expected answer.')).toBeVisible()
  expect(screen.getByText('No trace was recorded for this case.')).toBeVisible()
  expect(screen.getByText('Latency').nextSibling).toHaveTextContent('Not available')
  expect(screen.getByText('Estimated app cost').nextSibling).toHaveTextContent('Not available')
})

test('hostile and huge text stays text', async () => {
  const hostile = '<img src=x onerror=alert(1)>'
  setup(caseDetail({ output: hostile + 'x'.repeat(100_000) }))
  const { user, container } = open(URL)
  const answer = await waitFor(() => section("The app's answer"))
  expect(container.querySelector('main img')).toBeNull()
  const text = answer.getByText(/onerror=alert/)
  expect(text).toHaveAttribute('dir', 'auto')
  expect(text.textContent!.length).toBeLessThan(2100)
  await user.click(answer.getByRole('button', { name: 'Show all 100,028 characters' }))
  expect(answer.getByText(/onerror=alert/).textContent).toHaveLength(100_028)
})

test('null output says the app returned no answer', async () => {
  setup(caseDetail({ output: null }))
  open(URL)
  expect(await screen.findByText('The app returned no answer.')).toBeVisible()
})

test('an app failure shows its reason, and its evaluators as not scored', async () => {
  setup(caseDetail({ status: 'app_failed', output: null, response: null, error_kind: 'timeout', error_message: 'No reply within 30 s', results: [] }))
  open(URL)
  expect(await screen.findByText('App failed (timeout)')).toBeVisible()
  expect(screen.getByText('No reply within 30 s')).toBeVisible()
  await waitFor(() => expect(row('^Correctness')).toHaveTextContent('Not scored'))
})

test('judge scores name the rubric version and say Simulated', async () => {
  setup(caseDetail({ results: [
    result('judge_correctness', 'fail', { simulated: true, judge_cost_usd: '0.0002144' }),
    result('required_terms', 'pass'),
  ] }))
  open(URL)
  await screen.findByRole('heading', { name: 'Case S015' })
  expect(row('^Correctness')).toHaveTextContent('Rubric version 9fae24fa')
  expect(row('^Correctness')).toHaveTextContent('Simulated')
  expect(row('^Correctness')).toHaveTextContent('Estimated judge cost $0.000214')
  expect(row('^Required terms')).not.toHaveTextContent(/Rubric|Simulated/)
})

test('evidence that quotes a found document links to it', async () => {
  setup(caseDetail({
    response: { retrieved: [{ doc_id: 'other', text: 'Nothing here.', rank: 1 }, { doc_id: 'returns-policy', text: 'Most returns take 30 days to arrive.', rank: 2 }], tool_calls: [] },
    results: [result('judge_correctness', 'fail', { evidence: [{ quote: 'Returns take 30 days' }, { quote: 'not in any document' }, { missing: ['card'] }] })],
  }))
  open(URL)
  const link = await screen.findByRole('link', { name: 'in returns-policy' })
  const target = document.getElementById(link.getAttribute('href')!.slice(1))!
  expect(target).toHaveTextContent('Most returns take 30 days')
  expect(row('^Correctness')).toHaveTextContent('not in any document')
  expect(row('^Correctness')).toHaveTextContent('Missing: card')
  expect(screen.getAllByRole('link', { name: /^in / })).toHaveLength(1)
})

test('previous and next stay inside the current filter', async () => {
  const api = setup()
  api.set('GET /run-cases/rc-S021', caseDetail({ run_case_id: 'rc-S021' }, { case_id: 'S021' }))
  const filter = '?evaluator=judge_correctness&result=fail'
  const { user, at } = open(URL + filter)
  expect(await screen.findByText('Case 2 of 3 that match your filters')).toBeVisible()
  expect(api.last('GET /runs/r1/cases')?.query.get('result')).toBe('fail')
  expect(screen.getByRole('link', { name: 'Previous: S013' })).toHaveAttribute('href', `/p/p1/runs/r1/cases/rc-S013${filter}`)
  await user.click(screen.getByRole('link', { name: 'Next: S021' }))
  expect(at()).toBe(`/p/p1/runs/r1/cases/rc-S021${filter}`)
  expect(await screen.findByRole('heading', { name: 'Case S021' })).toBeVisible()
  expect(screen.queryByRole('link', { name: /^Next/ })).toBeNull()
  expect(screen.getByRole('link', { name: 'Back to support-assistant v2' })).toHaveAttribute('href', `/p/p1/runs/r1${filter}`)
  expect(api.count('GET /runs/r1/cases')).toBe(1)
})

test('previous and next look past the first page of the list', async () => {
  const api = setup(caseDetail(), (r: { query: URLSearchParams }) =>
    r.query.get('cursor') ? cases([runCase('S015', {}), runCase('S016', {})], 3) : cases([runCase('S014', {})], 3, 100, 'next'))
  open(URL)
  expect(await screen.findByRole('link', { name: 'Next: S016' })).toBeVisible()
  expect(screen.getByRole('link', { name: 'Previous: S014' })).toBeVisible()
  expect(screen.getByText('Case 2 of 3')).toBeVisible()
  expect(api.count('GET /runs/r1/cases')).toBe(2)
})

test('a case outside the filters says so', async () => {
  setup(caseDetail(), cases([], 0))
  open(`${URL}?tag=other`)
  expect(await screen.findByText('This case does not match your filters')).toBeVisible()
})

test('a case under the wrong run, or not there, is not found', async () => {
  setup(caseDetail({ run_id: 'another' }))
  const { unmount } = open(URL)
  expect(await screen.findByRole('heading', { name: 'Case not found' })).toBeVisible()
  unmount()
  setup(problem(404, 'Not found', 'not_found'))
  open(URL)
  expect(await screen.findByRole('heading', { name: 'Case not found' })).toBeVisible()
})

test('a trace that fails to load leaves the rest of the page', async () => {
  const api = setup()
  api.set('GET /traces/t1', problem(500, 'Database is busy'))
  open(URL)
  expect(await screen.findByText('Database is busy')).toBeVisible()
  expect(screen.getByText('Sorry, I could not find that.')).toBeVisible()
})

test('the case list leads here with its filters, and the page opens at the top', async () => {
  setup()
  const top = vi.spyOn(window, 'scrollTo')
  const { user, at } = open('/p/p1/runs/r1?tag=critical')
  const link = await screen.findByRole('link', { name: 'S015' })
  top.mockClear()
  await user.click(link)
  expect(at()).toBe(`${URL}?tag=critical`)
  expect(top).toHaveBeenCalled()
})

test('evidence never repeats the reason or the tool calls shown below', async () => {
  setup(caseDetail({ results: [
    result('judge_correctness', 'fail', { rationale: 'Words not in the answer: original, card', evidence: [{ quote: 'original' }, { quote: 'a new fact' }] }),
    result('required_terms', 'fail', { rationale: 'Missing: card', evidence: [{ missing: ['card'] }] }),
    result('tool_arguments', 'fail', { rationale: '1 of 2 expected calls missing', evidence: [{ calls: [{ name: 'send_mail', arguments: {} }], missing: [{ name: 'lookup_order', arguments: { order_id: 'ORD-1001' } }] }] }),
  ] }))
  open(URL)
  await screen.findByRole('heading', { name: 'Case S015' })
  expect(row('^Correctness').textContent!.match(/original/g)).toHaveLength(1)
  expect(row('^Correctness')).toHaveTextContent('a new fact')
  expect(row('^Required terms').textContent!.match(/card/g)).toHaveLength(1)
  expect(row('^Tool arguments')).toHaveTextContent('Missing: lookup_order {"order_id":"ORD-1001"}')
  expect(row('^Tool arguments')).not.toHaveTextContent('send_mail')
})

test('an override needs a reason, and the page keeps the original score beside it', async () => {
  localStorage.clear()
  const made = { status: 'pass' as const, reason: 'The judge missed a synonym', author: 'Ann', created_at: '2026-12-01T12:00:00Z' }
  const api = setup()
  api.set('POST /evaluation-results/res-judge_correctness/overrides', () => {
    api.set('GET /run-cases/rc-S015', caseDetail({ results: [result('judge_correctness', 'fail', { overrides: [made] })] }))
    return made
  })
  const { user } = open(URL)
  await user.click(await screen.findByRole('button', { name: 'Override Correctness' }))
  const dialog = within(screen.getByRole('dialog', { name: 'Override Correctness' }))
  await user.click(dialog.getByRole('button', { name: 'Save override' }))
  expect(dialog.getByText('Give the reason.')).toBeVisible()
  expect(dialog.getByText('Enter your name.')).toBeVisible()
  await user.type(dialog.getByLabelText('Reason'), 'The judge missed a synonym')
  await user.type(dialog.getByLabelText('Your name'), 'Ann')
  await user.click(dialog.getByRole('button', { name: 'Save override' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  expect(api.last('POST /evaluation-results/res-judge_correctness/overrides')!.body).toEqual({ status: 'pass', reason: 'The judge missed a synonym', author: 'Ann' })
  await waitFor(() => expect(row('^Correctness')).toHaveTextContent('Overridden by Ann'))
  expect(row('^Correctness')).toHaveTextContent('Failed') // the original
  expect(row('^Correctness')).toHaveTextContent('Passed')
  expect(row('^Correctness')).toHaveTextContent('The judge missed a synonym')
  expect(row('^Correctness')).toHaveTextContent('Dec 1, 2026')
})

test('only results that apply can be overridden, and only with a key that may write', async () => {
  const detail = caseDetail({ results: [result('judge_correctness', 'fail'), result('tool_arguments', 'not_applicable')] })
  const api = setup(detail)
  const { unmount } = open(URL)
  expect(await screen.findAllByRole('button', { name: /^Override/ })).toHaveLength(1)
  unmount()
  api.set('GET /session', { ...KEY_SESSION, scopes: ['read'] })
  open(URL)
  await screen.findByRole('heading', { name: 'Case S015' })
  expect(screen.queryByRole('button', { name: /^Override/ })).toBeNull()
})
