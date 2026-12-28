import { screen, waitFor, within } from '@testing-library/react'
import openapi from '../../openapi.json'
import { DEFAULT_LIMITS } from './new-run'
import { KEY_SESSION, cases, datasetVersion, page, run, versioned } from '../test/data'
import { fakeApi, open, problem } from '../test/render'

const NEW = '/p/p1/runs/new'
const setup = (session: unknown = KEY_SESSION) =>
  fakeApi({
    'GET /session': session,
    'GET /runs': page(),
    'GET /datasets': page({ id: 'd1', name: 'support', created_at: '2026-12-01T09:00:00Z', versions: [datasetVersion('v1', 1, { status: 'published', case_count: 100 }), datasetVersion('v2', 2)] }),
    'GET /configs': page(versioned('c2', 'support-assistant', 2, {}), versioned('c1', 'support-assistant', 1, {})),
    'POST /runs': run({ status: 'queued' }),
    'GET /runs/r1': run(),
    'GET /runs/r1/cases': cases([]),
    'GET /runs/r1/gate-results': page(),
  })
const pick = async (user: ReturnType<typeof open>['user']) => {
  await user.selectOptions(await screen.findByLabelText('Dataset'), await screen.findByRole('option', { name: 'support v1, 100 cases' }))
  await user.selectOptions(screen.getByLabelText('Configuration'), await screen.findByRole('option', { name: 'support-assistant v2' }))
}
const start = () => screen.getByRole('button', { name: 'Start run' })
const key = (r?: { headers: Headers }) => r?.headers.get('Idempotency-Key')

test('only published versions can be picked', async () => {
  setup()
  open(NEW)
  const list = await screen.findByLabelText('Dataset')
  await waitFor(() => expect(within(list).getAllByRole('option').map((o) => o.textContent)).toEqual(['Choose a dataset', 'support v1, 100 cases']))
})

test('limits start at the defaults of the API', () => {
  const limits = openapi.components.schemas.RunLimits.properties
  expect(DEFAULT_LIMITS).toMatchObject({ concurrency: limits.concurrency.default, timeout_s: limits.timeout_s.default, max_retries: limits.max_retries.default })
})

test('starting a run sends the choices and opens the run', async () => {
  const api = setup()
  const { user, at } = open(NEW)
  await screen.findByLabelText('Dataset')
  await user.click(start())
  expect(screen.getByLabelText('Dataset')).toHaveAccessibleDescription(/Choose a dataset/)
  expect(screen.getByLabelText('Configuration')).toHaveAccessibleDescription(/Choose a configuration/)
  await pick(user)
  await user.type(screen.getByLabelText('Most cases to run'), '10')
  await user.type(screen.getByLabelText('Cost ceiling (US dollars)'), '0.5')
  await user.click(start())
  await waitFor(() => expect(at()).toBe('/p/p1/runs/r1'))
  expect(api.last('POST /runs')?.body).toEqual({
    dataset_version_id: 'v1', config_id: 'c2',
    limits: { concurrency: 4, timeout_s: 30, max_retries: 2, max_cost_usd: '0.5', max_tokens: null, case_limit: 10 },
  })
})

test('double-clicking Start creates one run', async () => {
  const api = setup()
  const { user } = open(NEW)
  await pick(user)
  await user.dblClick(start())
  await waitFor(() => expect(api.count('POST /runs')).toBeGreaterThan(0))
  expect(new Set(api.sent.filter((r) => r.method === 'POST').map(key)).size).toBe(1)
})

test('trying again after a lost reply uses the same key; a changed request gets a new one', async () => {
  const api = setup()
  api.set('POST /runs', () => { throw new Error('gone') })
  const { user } = open(NEW)
  await pick(user)
  await user.click(start())
  expect(await screen.findByText(/could not be reached/)).toBeVisible()
  const first = key(api.last('POST /runs'))
  expect(first).toBeTruthy()
  await user.click(start())
  await waitFor(() => expect(api.count('POST /runs')).toBe(2))
  expect(key(api.last('POST /runs'))).toBe(first)
  api.set('POST /runs', problem(409, 'Archived'))
  await user.selectOptions(screen.getByLabelText('Configuration'), 'c1')
  await user.click(start())
  expect(await screen.findByText('Archived')).toBeVisible()
  expect(key(api.last('POST /runs'))).not.toBe(first)
})

test('limits outside what the API takes are refused beside the field', async () => {
  const api = setup()
  const { user } = open(NEW)
  await pick(user)
  const together = screen.getByLabelText('Cases at the same time')
  await user.clear(together)
  await user.type(together, '99')
  await user.click(start())
  expect(together).toHaveAccessibleDescription(/whole number from 1 to 32/)
  expect(api.count('POST /runs')).toBe(0)
})

test('links can choose the configuration and dataset; the run list leads here', async () => {
  setup()
  const { unmount } = open(`${NEW}?config=c1&dataset=v1`)
  await waitFor(() => expect(screen.getByLabelText('Configuration')).toHaveValue('c1'))
  expect(screen.getByLabelText('Dataset')).toHaveValue('v1')
  unmount()
  open('/p/p1/runs')
  expect(await screen.findByRole('link', { name: 'New run' })).toHaveAttribute('href', NEW)
})

test('with nothing to pick, it says what is missing', async () => {
  const api = setup()
  api.set('GET /datasets', page())
  api.set('GET /configs', page())
  open(NEW)
  expect(await screen.findByRole('link', { name: 'Import and publish a dataset' })).toHaveAttribute('href', '/p/p1/datasets')
  expect(screen.getByRole('link', { name: 'Create a configuration' })).toHaveAttribute('href', '/p/p1/configs/new')
})
