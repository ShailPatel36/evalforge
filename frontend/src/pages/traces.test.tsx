import { screen, waitFor, within } from '@testing-library/react'
import { KEY_SESSION, page, trace } from '../test/data'
import { fakeApi, open, problem } from '../test/render'

const setup = (list: unknown, detail: unknown = trace()) =>
  fakeApi({ 'GET /session': KEY_SESSION, 'GET /traces': list, 'GET /traces/t1': detail })

test('the list shows each trace, and is in the menu', async () => {
  setup(page(trace({ status: 'error', usage: {}, model: null })))
  const { user, at } = open('/p/p1/traces')
  const row = (await screen.findByRole('link', { name: 'answer question' })).closest('tr')!
  expect(row).toHaveTextContent('request-77')
  expect(row).toHaveTextContent('Had an error')
  expect(row).toHaveTextContent('490 ms')
  expect(row).toHaveTextContent('Simulated')
  expect(within(row).getAllByText(/Not available/)).toHaveLength(2) // model and tokens
  expect(within(screen.getByRole('navigation', { name: 'Project' })).getByRole('link', { name: 'Traces' })).toHaveAttribute('aria-current', 'page')
  await user.click(screen.getByRole('link', { name: 'answer question' }))
  expect(at()).toBe('/p/p1/traces/t1')
})

test('filters live in the address and reach the API', async () => {
  const api = setup((r: { query: URLSearchParams }) => (r.query.get('status') ? page() : page(trace())))
  const { user, at } = open('/p/p1/traces')
  await screen.findByRole('link', { name: 'answer question' })
  await user.selectOptions(screen.getByLabelText('Started'), 'day')
  await waitFor(() => expect(api.last('GET /traces')?.query.get('since')).toBeTruthy())
  const since = Date.parse(api.last('GET /traces')!.query.get('since')!)
  expect(Math.abs(Date.now() - since - 86_400_000)).toBeLessThan(10_000)
  await user.selectOptions(screen.getByLabelText('Status'), 'error')
  expect(await screen.findByText('No traces match these filters')).toBeVisible()
  expect(at()).toBe('/p/p1/traces?since=day&status=error')
  expect(api.count('GET /traces')).toBe(3)
})

test('no traces yet explains where they come from', async () => {
  setup(page())
  open('/p/p1/traces')
  expect(await screen.findByRole('heading', { name: 'No traces yet' })).toBeVisible()
  expect(screen.getByText(/POST \/traces/)).toBeVisible()
})

test('one trace shows its steps, input and output', async () => {
  setup(page(), trace({ output: { answer: '<b>No</b>' } }))
  const { container } = open('/p/p1/traces/t1')
  expect(await screen.findByRole('heading', { name: 'answer question' })).toBeVisible()
  expect(screen.getByText('Simulated')).toBeVisible()
  expect(screen.getByText('Tokens in / out').nextSibling).toHaveTextContent('172 / 17')
  expect(screen.getByRole('row', { name: /^write answer/ })).toBeVisible()
  expect(screen.getByText('Can the money go to a different card?')).toBeVisible()
  expect(screen.getByText(/<b>No<\/b>/)).toBeVisible()
  expect(container.querySelector('main b')).toBeNull()
})

test('a trace with nothing recorded says so, and one that is not there is not found', async () => {
  setup(page(), trace({ input: null, output: null }))
  const { unmount } = open('/p/p1/traces/t1')
  expect(await screen.findAllByText('Nothing was recorded.')).toHaveLength(2)
  unmount()
  setup(page(), problem(404, 'Not found', 'not_found'))
  open('/p/p1/traces/t1')
  expect(await screen.findByRole('heading', { name: 'Trace not found' })).toBeVisible()
})
