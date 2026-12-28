import { act, screen } from '@testing-library/react'
import { vi } from 'vitest'
import type { Schema } from '../api/client'
import { KEY_SESSION, page } from '../test/data'
import { fakeApi, open } from '../test/render'

const item = (id: string, more: Partial<Schema<'RunListItem'>> = {}): Schema<'RunListItem'> => ({
  id,
  status: 'completed',
  stop_reason: null,
  created_at: '2026-12-01T10:00:00Z',
  finished_at: '2026-12-01T10:01:00Z',
  dataset_version_id: 'v1',
  dataset: { name: 'support', version: 1 },
  config: { name: 'support-assistant', version: 2 },
  progress: { total: 100, pending: 0, running: 0, succeeded: 100, app_failed: 0, skipped: 0 },
  evaluators: { judge_correctness: { passed: 48, scored: 100 }, judge_groundedness: { passed: 65, scored: 100 }, forbidden_tools: { passed: 93, scored: 93 } },
  gate: 'fail',
  simulated: true,
  ...more,
})
const setup = (runs: unknown) => fakeApi({ 'GET /session': KEY_SESSION, 'GET /runs': runs })

test('no runs yet: explains how to start one', async () => {
  setup(page())
  open('/p/p1/runs')
  expect(await screen.findByRole('heading', { name: 'No runs yet' })).toBeVisible()
  expect(screen.getByText(/evalforge run/)).toBeVisible()
})

test('a row shows the weakest results first, with denominators, the gate and Simulated', async () => {
  setup(page(item('r1')))
  open('/p/p1/runs')
  const row = (await screen.findByRole('link', { name: 'support-assistant v2' })).closest('tr')!
  expect(row).toHaveTextContent('Correctness 48 of 100')
  expect(row).toHaveTextContent('Groundedness 65 of 100')
  expect(row).toHaveTextContent('1 more')
  expect(row).toHaveTextContent('Gate blocked')
  expect(row).toHaveTextContent('Simulated')
  expect(screen.getByRole('link', { name: 'support-assistant v2' })).toHaveAttribute('href', '/p/p1/runs/r1')
})

test('nothing scored yet is Not available, and comes before any score', async () => {
  setup(page(item('r1', { gate: null, evaluators: { a: { passed: 9, scored: 10 }, regex: { passed: 0, scored: 0 } } })))
  open('/p/p1/runs')
  const row = (await screen.findByRole('link', { name: 'support-assistant v2' })).closest('tr')!
  expect(row).toHaveTextContent(/Regular expression Not available.*A 9 of 10/)
  expect(row).toHaveTextContent('Not checked')
})

test('the status filter lives in the address and has its own empty message', async () => {
  const api = setup((r: { query: URLSearchParams }) => (r.query.get('status') ? page() : page(item('r1'))))
  const { user, at } = open('/p/p1/runs')
  await screen.findByRole('link', { name: 'support-assistant v2' })
  await user.selectOptions(screen.getByLabelText('Status'), 'failed')
  expect(await screen.findByText('No runs match this filter')).toBeVisible()
  expect(at()).toBe('/p/p1/runs?status=failed')
  expect(api.last('GET /runs')?.query.get('status')).toBe('failed')
})

test('the list refreshes only while a run is unfinished', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const active = item('r1', { status: 'running', progress: { total: 100, succeeded: 40, app_failed: 2, skipped: 0 } })
  const api = setup(page(active))
  open('/p/p1/runs')
  expect(await screen.findByText('42 of 100 cases')).toBeVisible()
  api.set('GET /runs', page(item('r1')))
  await act(() => vi.advanceTimersByTimeAsync(5100))
  expect(await screen.findByText('Completed', { selector: '.status' })).toBeVisible()
  await act(() => vi.advanceTimersByTimeAsync(20_000))
  expect(api.count('GET /runs')).toBe(2)
})
