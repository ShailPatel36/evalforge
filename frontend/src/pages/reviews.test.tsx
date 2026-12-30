import { screen, waitFor, within } from '@testing-library/react'
import { KEY_SESSION, page, rating, reviewItem, reviewRow, reviewSet, runItem } from '../test/data'
import { fakeApi, open, problem } from '../test/render'

const BASE = '/p/p1/reviews'
const RATE = `${BASE}/s1/rate`
const setup = (more: Record<string, unknown> = {}) => fakeApi({
  'GET /session': KEY_SESSION,
  'GET /review-sets': page(reviewSet()),
  'GET /review-sets/s1': reviewSet(),
  'GET /review-sets/s1/items': [reviewRow(1, { rated: true, needs_decision: [] }), reviewRow(2), reviewRow(3)],
  'GET /review-items/i1': reviewItem(1, { own: [rating('Ann', 'correctness', 'pass'), rating('Ann', 'groundedness', 'fail', 'Look at the date')], others: [], final: [], needs_decision: [] }),
  'GET /review-items/i2': reviewItem(2),
  'GET /review-items/i3': reviewItem(3),
  ...more,
})
beforeEach(() => localStorage.clear())
const question = (name: string) => within(screen.getByRole('group', { name }))
const correct = () => question('Is the answer correct?')
const supported = () => question('Is every claim in it supported?')
const save = () => screen.getByRole('button', { name: 'Save and next' })
const answerShown = (n: number) => screen.findByText(`Answer number ${n}`)

// --- the list and one set

test('lists the reviews with how far each reviewer is', async () => {
  setup()
  open(BASE)
  const row = await screen.findByRole('row', { name: /calibration/ })
  expect(row).toHaveTextContent('Ann: 1 of 3')
  expect(row).toHaveTextContent('Bo: 0 of 3')
  expect(within(row).getByRole('link', { name: 'calibration' })).toHaveAttribute('href', expect.stringMatching(/reviews\/s1$/))
})

test('makes a review from finished runs', async () => {
  const api = setup({
    'GET /runs': page(runItem('r1'), runItem('r2', { config: { name: 'support-assistant', version: 3 } }), runItem('r3', { status: 'running' })),
    'POST /review-sets': reviewSet(),
  })
  const { user, at } = open(`${BASE}/new`)
  await user.type(await screen.findByLabelText('Name'), 'calibration')
  await user.type(screen.getByLabelText('Reviewers'), 'Ann\nBo\n')
  expect(screen.getAllByRole('checkbox', { name: /support-assistant/ })).toHaveLength(2) // not the one still running
  await user.click(screen.getByRole('button', { name: 'Create review' }))
  expect(screen.getByText('Choose at least one run.')).toBeVisible()
  await user.click(screen.getByRole('checkbox', { name: /support-assistant v3/ }))
  await user.click(screen.getByRole('button', { name: 'Create review' }))
  await waitFor(() => expect(at()).toBe(`${BASE}/s1`))
  expect(api.last('POST /review-sets')!.body).toEqual({
    name: 'calibration', questions: ['correctness', 'groundedness'], reviewers: ['Ann', 'Bo'], run_ids: ['r2'], select: 'all', limit: 50,
  })
})

test('a set lists its answers for one reviewer, and names a disagreement', async () => {
  setup({ 'GET /review-sets/s1/items': [reviewRow(1, { rated: true, needs_decision: ['correctness'] }), reviewRow(2)] })
  open(`${BASE}/s1?as=Ann`)
  expect(await screen.findByRole('link', { name: 'Continue as Ann' })).toHaveAttribute('href', expect.stringMatching(/rate\?as=Ann$/))
  expect(screen.getByRole('link', { name: 'Start as Bo' })).toBeVisible()
  expect(await screen.findByRole('row', { name: /Question 1\?/ })).toHaveTextContent('Reviewers disagree')
  expect(screen.getByRole('row', { name: /Question 2\?/ })).toHaveTextContent('Not rated')
})

// --- rating

test('opens the first answer that is not rated yet', async () => {
  setup()
  const { at } = open(`${RATE}?as=Ann`)
  expect(await answerShown(2)).toBeVisible()
  expect(at()).toBe(`${RATE}/i2?as=Ann`)
  expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Answer 2 of 3')
  expect(screen.getByText('1 of 3 rated')).toBeVisible()
  expect(screen.getByText('Reviewer: Ann')).toBeVisible()
})

test('shows what is needed to rate, and nothing about a run or a score', async () => {
  const api = setup()
  const { container } = open(`${RATE}/i2?as=Ann`)
  await answerShown(2)
  expect(screen.getByText('Question 2?')).toBeVisible()
  expect(screen.getByText('Within 5 working days.')).toBeVisible()
  expect(screen.getByText('Returns are free.')).toBeVisible()
  expect(screen.getByText('The app called no tools.')).toBeVisible()
  expect(container.querySelector('main')).not.toHaveTextContent(/score|judge|simulated|version|support-assistant/i)
  expect(container.querySelector('main a[href*="/runs"]')).toBeNull()
  expect(api.sent.some((r) => /run/.test(r.path))).toBe(false)
})

test('rates by keyboard and goes on to the next answer', async () => {
  const rated = reviewRow(1, { rated: true, needs_decision: [] })
  const api = setup({ 'POST /review-items/i2/ratings': () => {
    api.set('GET /review-sets/s1/items', [rated, reviewRow(2, { rated: true, needs_decision: [] }), reviewRow(3)])
    return reviewItem(2)
  } })
  const { user, at } = open(`${RATE}/i2?as=Ann`)
  await answerShown(2)
  await user.keyboard('1')
  expect(correct().getByRole('radio', { name: /Yes/ })).toBeChecked()
  await user.keyboard('26')
  expect(correct().getByRole('radio', { name: /No/ })).toBeChecked()
  expect(supported().getByRole('radio', { name: /Cannot tell/ })).toBeChecked()
  await user.keyboard('{Enter}')
  expect(await answerShown(3)).toBeVisible()
  expect(at()).toBe(`${RATE}/i3?as=Ann`)
  expect(api.last('POST /review-items/i2/ratings')!.body).toEqual({
    reviewer: 'Ann', answers: { correctness: 'fail', groundedness: 'unsure' }, note: '', final: false,
  })
  expect(correct().getAllByRole('radio').some((r) => (r as HTMLInputElement).checked)).toBe(false) // nothing carried over
  expect(screen.getByText('2 of 3 rated')).toBeVisible()
})

test('digits typed in the note stay text', async () => {
  setup()
  const { user } = open(`${RATE}/i2?as=Ann`)
  await answerShown(2)
  await user.type(screen.getByLabelText('Note (optional)'), 'Off by 14 days')
  expect(screen.getByLabelText('Note (optional)')).toHaveValue('Off by 14 days')
  expect(screen.getAllByRole('radio').some((r) => (r as HTMLInputElement).checked)).toBe(false)
})

test('the number keys can be turned off, and stay off', async () => {
  setup()
  const { user, unmount } = open(`${RATE}/i2?as=Ann`)
  await answerShown(2)
  await user.click(screen.getByRole('checkbox', { name: /number keys/ }))
  await user.keyboard('1')
  expect(correct().getByRole('radio', { name: 'Yes' })).not.toBeChecked()
  unmount()
  open(`${RATE}/i2?as=Ann`)
  await answerShown(2)
  expect(screen.getByRole('checkbox', { name: /number keys/ })).not.toBeChecked()
})

test('both questions are needed', async () => {
  const api = setup()
  const { user } = open(`${RATE}/i2?as=Ann`)
  await answerShown(2)
  await user.keyboard('1')
  await user.click(save())
  expect(supported().getByText('Choose an answer.')).toBeVisible()
  expect(correct().queryByText('Choose an answer.')).toBeNull()
  expect(api.count('POST /review-items/i2/ratings')).toBe(0)
})

test('a failed save keeps what was chosen', async () => {
  setup({ 'POST /review-items/i2/ratings': problem(503, 'The database is not available') })
  const { user, at } = open(`${RATE}/i2?as=Ann`)
  await answerShown(2)
  await user.keyboard('15')
  await user.type(screen.getByLabelText('Note (optional)'), 'Keep me')
  await user.click(save())
  expect(await screen.findByText('The database is not available')).toBeVisible()
  expect(at()).toBe(`${RATE}/i2?as=Ann`)
  expect(correct().getByRole('radio', { name: /Yes/ })).toBeChecked()
  expect(supported().getByRole('radio', { name: /No/ })).toBeChecked()
  expect(screen.getByLabelText('Note (optional)')).toHaveValue('Keep me')
})

test('going back shows your own earlier rating', async () => {
  setup()
  const { user } = open(`${RATE}/i2?as=Ann`)
  await answerShown(2)
  await user.click(screen.getByRole('link', { name: 'Back' }))
  await answerShown(1)
  expect(correct().getByRole('radio', { name: /Yes/ })).toBeChecked()
  expect(supported().getByRole('radio', { name: /No/ })).toBeChecked()
  expect(screen.getByLabelText('Note (optional)')).toHaveValue('Look at the date')
})

test('after the last answer it says that all are rated', async () => {
  const rows = (rated: boolean) => [reviewRow(1, { rated: true, needs_decision: [] }), reviewRow(2, { rated })]
  const api = setup({
    'GET /review-sets/s1/items': rows(false),
    'POST /review-items/i2/ratings': () => { api.set('GET /review-sets/s1/items', rows(true)); return reviewItem(2) },
  })
  const { user, at } = open(`${RATE}/i2?as=Ann`)
  await answerShown(2)
  await user.keyboard('14{Enter}')
  await waitFor(() => expect(at()).toBe(`${BASE}/s1?as=Ann`))
  expect(await screen.findByText('Every answer is rated. Thank you, Ann.')).toBeVisible()
})

test('a disagreement can be settled with a reason', async () => {
  const both = { own: [rating('Ann', 'correctness', 'pass'), rating('Ann', 'groundedness', 'pass')], others: [rating('Bo', 'correctness', 'fail', 'Wrong day'), rating('Bo', 'groundedness', 'pass')] }
  const settled = reviewItem(1, { ...both, final: [rating('Ann', 'correctness', 'fail', 'Bo is right')], needs_decision: [] })
  const api = setup({
    'GET /review-items/i1': reviewItem(1, { ...both, final: [], needs_decision: ['correctness'] }),
    'POST /review-items/i1/ratings': () => { api.set('GET /review-items/i1', settled); return settled },
  })
  const { user } = open(`${RATE}/i1?as=Ann`)
  await answerShown(1)
  expect(screen.getByRole('link', { name: 'Go to the final decision' })).toHaveAttribute('href', '#decision')
  const others = within(screen.getByRole('region', { name: 'What the reviewers said' }))
  expect(others.getByText('Wrong day')).toBeVisible()
  const decide = within(screen.getByRole('region', { name: 'Final decision' }))
  await user.click(decide.getByRole('radio', { name: 'No' }))
  await user.click(decide.getByRole('button', { name: 'Save decision' }))
  expect(decide.getByText('Give the reason.')).toBeVisible()
  await user.type(decide.getByLabelText('Reason'), 'Bo is right')
  await user.click(decide.getByRole('button', { name: 'Save decision' }))
  expect(await others.findByText('Bo is right')).toBeVisible()
  expect(api.last('POST /review-items/i1/ratings')!.body).toEqual({ reviewer: 'Ann', answers: { correctness: 'fail' }, note: 'Bo is right', final: true })
  expect(screen.queryByRole('region', { name: 'Final decision' })).toBeNull()
  expect(screen.queryByRole('link', { name: 'Go to the final decision' })).toBeNull()
})

test('a read-only key can look but gets no buttons', async () => {
  setup({ 'GET /session': { ...KEY_SESSION, scopes: ['read'] } })
  const { container, user } = open(`${RATE}/i2?as=Ann`)
  await answerShown(2)
  expect(container.querySelector('main button')).toBeNull()
  expect(screen.queryByRole('radio')).toBeNull()
  await user.keyboard('1')
  expect(screen.getByText(/Your key can only read/)).toBeVisible()
  expect(screen.getByRole('link', { name: 'Next' })).toHaveAttribute('href', expect.stringMatching(/i3\?as=Ann$/))
})

test('text from the app stays text', async () => {
  setup({ 'GET /review-items/i2': reviewItem(2, { output: 'Answer number 2', input: '<img src=x onerror=alert(1)>' }) })
  const { container } = open(`${RATE}/i2?as=Ann`)
  await answerShown(2)
  expect(container.querySelector('main img')).toBeNull()
})

test('a decision can be corrected', async () => {
  const both = { own: [rating('Ann', 'correctness', 'pass'), rating('Ann', 'groundedness', 'pass')], others: [rating('Bo', 'correctness', 'fail'), rating('Bo', 'groundedness', 'pass')], needs_decision: [] }
  const api = setup({
    'GET /review-items/i1': reviewItem(1, { ...both, final: [rating('Ann', 'correctness', 'fail', 'Bo is right')] }),
    'POST /review-items/i1/ratings': reviewItem(1, { ...both, final: [rating('Ann', 'correctness', 'pass', 'A slip')] }),
  })
  const { user } = open(`${RATE}/i1?as=Ann`)
  await user.click(await screen.findByRole('button', { name: 'Change decision' }))
  expect(screen.getByRole('button', { name: 'Keep decision' })).toHaveFocus() // the keyboard does not lose its place
  const decide = within(screen.getByRole('region', { name: 'Final decision' }))
  expect(decide.getByRole('radio', { name: 'No' })).toBeChecked()
  await user.click(decide.getByRole('radio', { name: 'Yes' }))
  await user.clear(decide.getByLabelText('Reason'))
  await user.type(decide.getByLabelText('Reason'), 'A slip')
  await user.click(decide.getByRole('button', { name: 'Save decision' }))
  expect(await screen.findByText('A slip')).toBeVisible()
  expect(api.last('POST /review-items/i1/ratings')!.body).toEqual({ reviewer: 'Ann', answers: { correctness: 'pass' }, note: 'A slip', final: true })
  expect(screen.queryByRole('region', { name: 'Final decision' })).toBeNull()
})

test('finishing a review says what it closes, and then opens the comparison', async () => {
  const api = setup({ 'POST /review-sets/s1/finish': () => { const done = reviewSet({ finished_at: '2026-12-02T10:00:00Z' }); api.set('GET /review-sets/s1', done); return done } })
  const { user } = open(`${BASE}/s1`)
  await user.click(await screen.findByRole('button', { name: 'Finish review' }))
  const dialog = within(screen.getByRole('dialog', { name: 'Finish this review?' }))
  expect(dialog.getByText(/No rating can be added or changed after this/)).toBeVisible()
  expect(dialog.getByText('Bo: 0 of 3')).toBeVisible()
  await user.click(dialog.getByRole('button', { name: 'Finish review' }))
  expect(await screen.findByText(/This review was finished on/)).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Finish review' })).toBeNull()
  expect(screen.queryByRole('link', { name: 'Continue as Ann' })).toBeNull()
})

test('a review that cannot be finished yet says why', async () => {
  setup({ 'POST /review-sets/s1/finish': problem(422, 'There is nothing to compare until every reviewer has rated the same answer') })
  const { user } = open(`${BASE}/s1`)
  await user.click(await screen.findByRole('button', { name: 'Finish review' }))
  const dialog = within(screen.getByRole('dialog', { name: 'Finish this review?' }))
  await user.click(dialog.getByRole('button', { name: 'Finish review' }))
  expect(await dialog.findByText(/nothing to compare until every reviewer/)).toBeVisible()
})

test('a finished review can be read but not rated', async () => {
  setup({ 'GET /review-items/i2': reviewItem(2, { finished: true, needs_decision: [] }) })
  open(`${RATE}/i2?as=Ann`)
  await answerShown(2)
  expect(screen.getByText('This review is finished, so its ratings can no longer change.')).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Save and next' })).toBeNull()
})

test('says how the answers were chosen', async () => {
  setup({ 'GET /review-sets/s1': reviewSet({ select: 'failed' }) })
  open(`${BASE}/s1`)
  expect(await screen.findByText('Which answers: Answers that failed a check')).toBeVisible()
})

test('if the app found nothing, support is judged by the right documents, as the judge does', async () => {
  setup({ 'GET /review-items/i2': reviewItem(2, { retrieved: [] }) })
  open(`${RATE}/i2?as=Ann`)
  await answerShown(2)
  expect(supported().getByText('The app found no documents, so go by the documents that hold the right answer, or by what its tools returned.')).toBeVisible()
  expect(screen.getByText('Refunds take 5 working days.')).toBeVisible()
})

test('says when to choose yes and when no, by the rules the judges follow', async () => {
  setup()
  open(`${RATE}/i2?as=Ann`)
  await answerShown(2)
  expect(correct().getByText('Go by the expected answer. The meaning counts, not the wording.')).toBeVisible()
  expect(correct().getByRole('radio', { name: 'Yes' })).toHaveAccessibleDescription(/A small detail may be missing, and extra correct facts are fine/)
  expect(correct().getByRole('radio', { name: 'No' })).toHaveAccessibleDescription(/An important fact is missing or wrong/)
  expect(supported().getByText(/Go only by the documents the app found and what its tools returned.*even if it is not correct/)).toBeVisible()
  expect(supported().getByRole('radio', { name: 'Yes' })).toHaveAccessibleDescription(/every important claim/)
  expect(supported().getByRole('radio', { name: 'No' })).toHaveAccessibleDescription(/contradict/)
  expect(supported().getByRole('radio', { name: /Cannot tell/ })).toBeVisible()
})
