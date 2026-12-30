/**
 * Stands in for the server in the public demo. The replies were saved from a real run by demo/record_demo.py; the only
 * work done here is filtering lists, and the tests hold that against replies of the real API to the same filters.
 */
import meta from '../../demo-data/meta.json'
import { CAUSES } from '../lib/names'

type Row = Record<string, unknown>
type Replies = Record<string, unknown>
type Load<T> = () => Promise<{ default: T }>
interface Export { type: string; disposition: string; text: string }

const replies = import.meta.glob('../../demo-data/replies.json') as Record<string, Load<Record<string, Replies>>>
const details = import.meta.glob('../../demo-data/{cases,traces}/*.json') as Record<string, Load<Replies>>
const exports = import.meta.glob('../../demo-data/exports/*.json') as Record<string, Load<Record<string, Export>>>
const ID = /[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}/gi
const DATA = '../../demo-data'

const STATUSES: Record<string, RegExp> = {
  runs: /^(queued|running|completed|failed|cancelled)$/,
  traces: /^(ok|error)$/,
  cases: /^(pending|running|succeeded|app_failed|skipped)$/,
}
const RESULTS = /^(pass|fail|error|not_applicable|missing)$/

const problem = (status: number, code: string, message: string) =>
  Response.json({ error: { code, message, details: [], request_id: null } }, { status })
const missing = (message = 'Not found') => problem(404, 'not_found', message)

const has = (list: unknown, value: string) => Array.isArray(list) && list.includes(value)
const matches: Record<string, (row: Row, value: string, query: URLSearchParams) => boolean> = {
  status: (row, value) => row.status === value,
  name: (row, value) => row.name === value,
  dataset_version_id: (row, value) => row.dataset_version_id === value,
  tag: (row, value) => has(row.tags, value),
  cause: (row, value) => has(row.causes, value),
  since: (row, value) => Date.parse(String(row.started_at)) >= Date.parse(value),
  evaluator: (row, value, query) => ((row.results as Record<string, string>)[value] ?? 'missing') === query.get('result'),
}

function filtered(page: { items: Row[]; matched?: number }, query: URLSearchParams) {
  const active = [...query].filter(([name, value]) => value && name in matches)
  const items = page.items.filter((row) => active.every(([name, value]) => matches[name]!(row, value, query)))
  return { ...page, items, ...(page.matched === undefined ? {} : { matched: items.length }) }
}

/** A filter that the API would refuse. Only an address somebody typed can hold one. */
function badFilter(path: string, query: URLSearchParams, items: Row[]) {
  const [status, cause, evaluator, result] = ['status', 'cause', 'evaluator', 'result'].map((name) => query.get(name))
  const allowed = STATUSES[path.slice(path.lastIndexOf('/') + 1)]
  if (status && allowed && !allowed.test(status)) return `Unknown status '${status}'`
  if (cause && !(cause in CAUSES)) return `Unknown cause '${cause}'`
  if (!evaluator !== !result) return "Send 'evaluator' and 'result' together"
  if (result && !RESULTS.test(result)) return `Unknown result '${result}'`
  if (evaluator && !items.some((row) => evaluator in (row.results as object))) return `This run has no evaluator '${evaluator}'`
}

/** The run whose file holds this case or trace. */
function runWith(saved: Replies, field: 'run_case_id' | 'trace_id', id: string) {
  for (const [path, page] of Object.entries(saved)) {
    const run = /^\/runs\/([^/]+)\/cases$/.exec(path)?.[1]
    if (run && (page as { items: Row[] }).items.some((row) => row[field] === id)) return run
  }
}

export async function recordedFetch(input: string, init: RequestInit = {}): Promise<Response> {
  if ((init.method ?? 'GET') !== 'GET') return problem(403, 'forbidden', 'This is a saved demo. Nothing can be changed.')
  const { pathname: path, searchParams: query, search } = new URL(input.replace(ID, (id) => id.toLowerCase()), 'http://saved.demo')
  const all = (await replies[`${DATA}/replies.json`]!()).default
  const main = meta.tour.project
  if (path === '/session') return Response.json({ admin: false, scopes: ['read'], project: all[main]![`/projects/${main}`] })

  // Pages outside a project name none. They only ask for things by ID.
  const project = new Headers(init.headers).get('X-Project-Id')
  const saved = project ? all[project] : (Object.assign({}, ...Object.values(all)) as Replies)
  if (!saved) return missing()

  const [, kind, id = ''] = /^\/(run-cases|traces)\/([^/]+)$/.exec(path) ?? []
  if (kind) {
    const run = runWith(saved, kind === 'traces' ? 'trace_id' : 'run_case_id', id)
    const file = run && (await details[`${DATA}/${kind === 'traces' ? 'traces' : 'cases'}/${run}.json`]?.())
    return file && id in file.default ? Response.json(file.default[id]) : missing()
  }
  const report = /^\/runs\/([^/]+)\/export$/.exec(path)?.[1]
  if (report) {
    const file = `/runs/${report}` in saved && (await exports[`${DATA}/exports/${report}.json`]?.())
    const found = file && file.default[query.get('format') ?? 'json']
    if (!found) return missing('The reports of this run are not in the saved demo.')
    return new Response(found.text, { headers: { 'Content-Type': found.type, 'Content-Disposition': found.disposition } })
  }
  if (path === '/comparisons') {
    const pair = path + search
    return pair in saved ? Response.json(saved[pair]) : missing('This pair of runs is not in the saved demo.')
  }
  if (!(path in saved)) return missing()
  const reply = saved[path]
  const isPage = typeof reply === 'object' && reply !== null && 'items' in reply && 'next_cursor' in reply
  if (!isPage) return Response.json(reply)
  const page = reply as { items: Row[] }
  const refused = badFilter(path, query, page.items)
  return refused ? problem(422, 'invalid_input', refused) : Response.json(filtered(page, query))
}
