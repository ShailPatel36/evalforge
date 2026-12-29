import { screen, within } from '@testing-library/react'
import { EVALUATORS, KEY_SESSION, POLICY_BODY, page, versioned } from '../test/data'
import { fakeApi, open, problem } from '../test/render'

const policy = versioned('pol1', 'support-release', 1, POLICY_BODY)
const setup = (list: unknown = page(policy), session: unknown = KEY_SESSION) =>
  fakeApi({ 'GET /session': session, 'GET /gate-policies': list, 'GET /gate-policies/pol1': policy, 'GET /evaluators': EVALUATORS })

test('the list shows each version and its rules in words', async () => {
  setup()
  const { user } = open('/p/p1/policies')
  const row = (await screen.findByRole('rowheader', { name: /support-release v1/ })).closest('tr')!
  await user.click(within(row).getByText('Rules'))
  expect(row).toHaveTextContent('Correctness must pass at least 85% of scored cases')
  expect(row).toHaveTextContent('may be at most 3 points below the baseline')
  expect(row).toHaveTextContent('at most 1.2 times the baseline')
  expect(row).toHaveTextContent('at most 2%')
  expect(within(row).getByRole('link', { name: 'New version of support-release' })).toHaveAttribute('href', '/p/p1/policies/new?from=pol1')
})

test('no policies yet explains what one is, and a read-only key is offered nothing to press', async () => {
  setup(page(), { ...KEY_SESSION, scopes: ['read'] })
  open('/p/p1/policies')
  expect(await screen.findByRole('heading', { name: 'No release policies yet' })).toBeVisible()
  expect(screen.queryByRole('link', { name: 'New policy' })).toBeNull()
})

test('percent fields: typing 85 sends 0.85, and 0.85 is questioned', async () => {
  const api = setup(page())
  api.set('POST /gate-policies', policy)
  const { user, at } = open('/p/p1/policies/new')
  await user.type(await screen.findByLabelText('Name'), 'support-release')
  const field = await screen.findByLabelText('Correctness (%)')
  await user.type(field, '0.85')
  await user.click(screen.getByRole('button', { name: 'Save policy' }))
  expect(screen.getByText('0.85% is less than 1%. Did you mean 85%?')).toBeVisible()
  expect(api.count('POST /gate-policies')).toBe(0)
  await user.click(screen.getByRole('button', { name: 'Use 85%' }))
  expect(field).toHaveValue('85')
  await user.click(screen.getByRole('button', { name: 'Save policy' }))
  expect(await screen.findByText(/support-release v1 is saved/)).toBeVisible()
  expect(at()).toBe('/p/p1/policies')
  expect(api.last('POST /gate-policies')?.body).toEqual({
    name: 'support-release', min_pass_rate: { judge_correctness: 0.85 }, max_regression_points: null, max_p95_ratio: null,
    max_avg_cost_usd: null, max_eval_error_rate: 0.02, min_coverage: 0.95, critical_tag: 'critical', forbid_tool_violations: false,
  })
})

test('a really small percentage can be kept', async () => {
  const api = setup(page())
  api.set('POST /gate-policies', policy)
  const { user } = open('/p/p1/policies/new')
  await user.type(await screen.findByLabelText('Name'), 'strict')
  const errors = screen.getByLabelText('Most evaluation errors allowed (%)')
  await user.clear(errors)
  await user.type(errors, '0.5')
  await user.click(screen.getByRole('button', { name: 'Keep 0.5%' }))
  await user.click(screen.getByRole('button', { name: 'Save policy' }))
  expect((api.last('POST /gate-policies')?.body as typeof POLICY_BODY).max_eval_error_rate).toBe(0.005)
})

test('saving an edited policy says it creates version 2 and leaves version 1 alone', async () => {
  const api = setup()
  api.set('POST /gate-policies', versioned('pol9', 'support-release', 2, POLICY_BODY))
  const { user } = open('/p/p1/policies/new?from=pol1')
  expect(await screen.findByText('Saving creates version 2. Version 1 and every decision made with it stay as they are.')).toBeVisible()
  const field = await screen.findByLabelText('Correctness (%)')
  expect(field).toHaveValue('85')
  expect(screen.getByLabelText('Largest drop from the baseline (points)')).toHaveValue('3')
  await user.clear(field)
  await user.type(field, '90')
  await user.click(screen.getByRole('button', { name: 'Save policy' }))
  expect(await screen.findByText(/support-release v2 is saved/)).toBeVisible()
  expect(api.last('POST /gate-policies')?.body).toEqual({ ...POLICY_BODY, min_pass_rate: { judge_correctness: 0.9 } })
})

test('saving without a change says so', async () => {
  const api = setup()
  api.set('POST /gate-policies', policy)
  const { user } = open('/p/p1/policies/new?from=pol1')
  await user.click(await screen.findByRole('button', { name: 'Save policy' }))
  expect(await screen.findByText('These rules are already saved as support-release v1, so no new version was made.')).toBeVisible()
})

test('numbers that make no sense are refused beside the field, and the API message is shown', async () => {
  const api = setup(page())
  const { user } = open('/p/p1/policies/new')
  await user.type(await screen.findByLabelText('Name'), 'x')
  const field = await screen.findByLabelText('Correctness (%)')
  await user.type(field, '120')
  await user.type(screen.getByLabelText('Largest drop from the baseline (points)'), 'three')
  await user.click(screen.getByRole('button', { name: 'Save policy' }))
  expect(field).toHaveAccessibleDescription(/Enter a number from 0 to 100/)
  expect(screen.getByLabelText('Largest drop from the baseline (points)')).toHaveAccessibleDescription(/Enter a number from 0 to 100/)
  expect(api.count('POST /gate-policies')).toBe(0)
  await user.clear(field)
  await user.clear(screen.getByLabelText('Largest drop from the baseline (points)'))
  api.set('POST /gate-policies', problem(422, 'The request is not valid', 'invalid', [{ field: 'critical_tag', message: 'Too odd' }]))
  await user.click(screen.getByRole('button', { name: 'Save policy' }))
  expect(await screen.findByText('Too odd')).toBeVisible()
  expect(screen.getByLabelText('Name')).toHaveValue('x')
})

test('rules show each limit exactly as it was saved', async () => {
  setup(page(versioned('pol1', 'support-release', 1, { ...POLICY_BODY, min_coverage: 0.9755, max_avg_cost_usd: '0.1234', max_p95_ratio: 1.125 })))
  const { user } = open('/p/p1/policies')
  const row = (await screen.findByRole('rowheader', { name: /support-release v1/ })).closest('tr')!
  await user.click(within(row).getByText('Rules'))
  expect(row).toHaveTextContent('At least 97.55% of cases')
  expect(row).toHaveTextContent('at most $0.1234 per case')
  expect(row).toHaveTextContent('at most 1.125 times the baseline')
})
