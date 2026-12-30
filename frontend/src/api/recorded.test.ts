import checks from '../../demo-data/checks.json'
import meta from '../../demo-data/meta.json'
import { createApi } from './client'
import { recordedFetch } from './recorded'

const { tour } = meta
const inProject = { headers: { 'X-Project-Id': tour.project } }
const ask = async (path: string, init: RequestInit = inProject) => {
  const response = await recordedFetch(path, init)
  return { status: response.status, body: await response.json() }
}

describe('filters give what the real API gave', () => {
  for (const check of checks) {
    const query = new URLSearchParams(check.query as Record<string, string>).toString()
    it(`${check.path.replace(/[0-9a-f-]{36}/, 'ID')}?${query}`, async () => {
      const { body } = await ask(`${check.path}?${query}`)
      expect(body.items.map((i: Record<string, string>) => i.run_case_id ?? i.id ?? i.case_id)).toEqual(check.ids)
      expect(body.next_cursor).toBeNull()
      if ('matched' in check) expect([body.matched, body.total]).toEqual([check.matched, check.total])
    })
  }
})

it('traces since a moment leave out the older ones', async () => {
  const all = (await ask('/traces')).body.items
  const middle = all[10].started_at
  const later = (await ask(`/traces?since=${encodeURIComponent(middle)}`)).body.items
  expect(later.length).toBeGreaterThan(0)
  expect(later.length).toBeLessThan(all.length)
  expect(later.every((t: { started_at: string }) => Date.parse(t.started_at) >= Date.parse(middle))).toBe(true)
})

it('nothing can be changed', async () => {
  for (const method of ['POST', 'DELETE', 'PUT'])
    expect(await ask('/runs', { ...inProject, method })).toMatchObject({
      status: 403, body: { error: { code: 'forbidden', message: 'This is a saved demo. Nothing can be changed.' } },
    })
})

it('the session may read and nothing else', async () => {
  const { body } = await ask('/session', {})
  expect(body).toMatchObject({ admin: false, scopes: ['read'], project: { id: tour.project } })
})

it('an unknown address is an error in the form the pages know', async () => {
  expect(await ask('/runs/none')).toMatchObject({ status: 404, body: { error: { code: 'not_found' } } })
  expect(await ask('/run-cases/none')).toMatchObject({ status: 404 })
  expect(await ask('/runs', { headers: { 'X-Project-Id': 'none' } })).toMatchObject({ status: 404 })
})

it('two runs whose comparison was not saved', async () => {
  const { status, body } = await ask(`/comparisons?baseline=${tour.good}&candidate=${tour.agent.good}`)
  expect([status, body.error.message]).toEqual([404, 'This pair of runs is not in the saved demo.'])
})

it('one project cannot read another, as in the API', async () => {
  expect((await ask(`/runs/${tour.real.good}`)).status).toBe(404)
  expect((await ask(`/runs/${tour.real.good}`, { headers: { 'X-Project-Id': tour.real.project } })).status).toBe(200)
})

it('cases, traces and downloads work through the usual client', async () => {
  vi.stubGlobal('fetch', recordedFetch)
  const api = createApi(tour.project)
  const page = await api.get('/runs/{run_id}/cases', { path: { run_id: tour.weak }, query: { limit: 100 } })
  const first = page.items[0]!
  const detail = await api.get('/run-cases/{run_case_id}', { path: { run_case_id: first.run_case_id } })
  expect(detail.case.case_id).toBe(first.case_id)
  expect((await api.get('/traces/{trace_id}', { path: { trace_id: first.trace_id! } })).id).toBe(first.trace_id)
  const file = await api.download('/runs/{run_id}/export', { path: { run_id: tour.weak }, query: { format: 'markdown' } })
  expect(file.name).toBe(`run-${tour.weak}.md`)
  expect(file.blob.size).toBeGreaterThan(1000)
})

it('says so when a report was not saved', async () => {
  const { status, body } = await ask(`/runs/${tour.real.good}/export?format=json`, { headers: { 'X-Project-Id': tour.real.project } })
  expect([status, body.error.message]).toEqual([404, 'The reports of this run are not in the saved demo.'])
})

it('refuses filters that the API refuses', async () => {
  const cases = `/runs/${tour.weak}/cases`
  for (const path of [
    `${cases}?evaluator=bogus&result=missing`, `${cases}?evaluator=judge_correctness`, `${cases}?result=fail`,
    `${cases}?status=bogus`, `${cases}?cause=bogus`, '/runs?status=bogus', '/traces?status=bogus',
  ])
    expect(await ask(path), path).toMatchObject({ status: 422, body: { error: { code: 'invalid_input' } } })
})

it('takes an ID in capital letters, as the API does', async () => {
  expect((await ask(`/runs/${tour.weak.toUpperCase()}`)).status).toBe(200)
})
