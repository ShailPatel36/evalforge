import { screen, within } from '@testing-library/react'
import { KEY_SESSION, agreement, judge, reviewSet } from '../test/data'
import { fakeApi, open, problem } from '../test/render'
import type { Schema } from '../api/client'

const PATH = '/p/p1/reviews/s1/agreement'
const show = (...questions: Schema<'QuestionAgreement'>[]) => {
  fakeApi({ 'GET /session': KEY_SESSION, 'GET /review-sets/s1/agreement': agreement(questions) })
  return open(PATH)
}
const part = (name: string) => screen.findByRole('region', { name })

test('shows how often each judge agrees, with its interval and its model', async () => {
  show({ question: 'correctness', judges: [judge(), judge({ evaluator_version_id: 'v2', judge_model: 'gemini-x', simulated: false, agree: 36, rate: 0.9 })] })
  const correct = within(await part('Is the answer correct?'))
  const [, mock, real] = within(correct.getByRole('table', { name: /Judges/ })).getAllByRole('row')
  expect(mock).toHaveTextContent('mock')
  expect(mock).toHaveTextContent('Simulated')
  expect(mock).toHaveTextContent('30 of 40 (75%)')
  expect(mock).toHaveTextContent('60% to 87.5%')
  expect(mock).toHaveTextContent('0.47')
  expect(mock).toHaveTextContent('0.18 to 0.72')
  expect(real).toHaveTextContent('gemini-x')
  expect(real).not.toHaveTextContent('Simulated')
})

test('lists each answer where the judge and the people differ, with its case', async () => {
  show({ question: 'correctness', judges: [judge()] })
  const row = await screen.findByRole('row', { name: /Question 2\?/ })
  expect(row).toHaveTextContent('All terms match')
  expect(within(row).getAllByRole('cell').map((c) => c.textContent)).toEqual(expect.arrayContaining(['Yes', 'No']))
  expect(within(row).getByRole('link', { name: 'Question 2?' })).toHaveAttribute('href', expect.stringMatching(/\/p\/p1\/runs\/r1\/cases\/rc9$/))
})

test('too few ratings give no kappa, and say why', async () => {
  show({ question: 'correctness', judges: [judge({ n: 2, agree: 2, rate: 1, rate_low: null, rate_high: null, kappa: null, kappa_low: null, kappa_high: null, note: 'Too few rated answers', unrated: 37, undecided: 1, differences: [] })] })
  const table = await screen.findByRole('table', { name: /Judges/ })
  expect(table).toHaveTextContent('2 of 2 (100%)')
  expect(table).toHaveTextContent('Not available')
  expect(table).toHaveTextContent('Too few rated answers')
  expect(table).toHaveTextContent('37 not rated by every reviewer')
  expect(table).toHaveTextContent('1 without a final decision')
  expect(screen.getByText('The judge and the people agree on every answer compared so far.')).toBeVisible()
})

test('nothing rated is "Not done", never 0%', async () => {
  const none = { n: 0, agree: 0, rate: null, rate_low: null, rate_high: null, kappa: null, kappa_low: null, kappa_high: null, differences: [] }
  show({ question: 'correctness', judges: [judge({ ...none, status: 'not_done', unrated: 40 })] }, { question: 'groundedness', judges: [] })
  const table = await screen.findByRole('table', { name: /Judges/ })
  expect(table).toHaveTextContent('Not done')
  expect(table).not.toHaveTextContent('0%')
  expect(await part('Is every claim in it supported?')).toHaveTextContent('No judge has scored these answers for this question.')
  expect(screen.queryByText(/agree on every answer/)).toBeNull()
})

test('the review leads to it, and an unknown review is named', async () => {
  fakeApi({ 'GET /session': KEY_SESSION, 'GET /review-sets/s1': reviewSet(), 'GET /review-sets/s1/agreement': problem(404, 'Not found') })
  const { user } = open('/p/p1/reviews/s1')
  await user.click(await screen.findByRole('link', { name: 'Compare the judges with the reviewers' }))
  expect(await screen.findByText(/Review.*not/i)).toBeVisible()
})

test('before the review is finished it shows no judge, only how far the reviewers are', async () => {
  fakeApi({ 'GET /session': KEY_SESSION, 'GET /review-sets/s1/agreement': agreement([], { finished_at: null, progress: { Ann: 40, Bo: 12 } }) })
  open(PATH)
  expect(await screen.findByText(/The judges stay hidden until this review is finished/)).toBeVisible()
  expect(screen.getByText('Bo: 12 of 40')).toBeVisible()
  expect(screen.queryByRole('table')).toBeNull()
})

test.each([
  ['failed', /picked because they failed a check.*Reports do not use this review/],
  ['disputed', /picked because they were unclear.*Reports do not use this review/],
  [null, /was not stored.*Reports do not use this review/],
] as const)('says when the answers are not typical (%s)', async (select, text) => {
  fakeApi({ 'GET /session': KEY_SESSION, 'GET /review-sets/s1/agreement': agreement([{ question: 'correctness', judges: [judge()] }], { select }) })
  open(PATH)
  expect(await screen.findByText(text)).toBeVisible()
})
