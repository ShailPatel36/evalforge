import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import type { Schema } from '../api/client'
import { useApi, useGet, useProject } from '../api/queries'
import { ErrorNotice, Field, Loading, PageHeading, fieldError } from '../components/ui'
import { count } from '../lib/format'
import { toNumber } from '../lib/numbers'
import { NotAllowed } from './not-allowed'

/** The API's own defaults. A test checks that they still match. */
export const DEFAULT_LIMITS = { concurrency: 4, timeout_s: 30, max_retries: 2 }
type Name = 'concurrency' | 'timeout_s' | 'max_retries' | 'max_cost_usd' | 'max_tokens' | 'case_limit'
interface Limit { name: Name; label: string; hint?: string; wrong: string; fits: (x: number) => boolean }
const whole = Number.isSafeInteger
const LIMITS: Limit[] = [
  { name: 'concurrency', label: 'Cases at the same time', wrong: 'Enter a whole number from 1 to 32.', fits: (x) => whole(x) && x >= 1 && x <= 32 },
  { name: 'timeout_s', label: 'Longest wait for an answer (seconds)', wrong: 'Enter a number above 0, up to 600.', fits: (x) => x > 0 && x <= 600 },
  { name: 'max_retries', label: 'Tries again after a failure', wrong: 'Enter a whole number from 0 to 5.', fits: (x) => whole(x) && x >= 0 && x <= 5 },
  { name: 'max_cost_usd', label: 'Cost ceiling (US dollars)', hint: 'App and judges, estimated. Empty means no ceiling.', wrong: 'Enter an amount above 0.', fits: (x) => x > 0 },
  { name: 'max_tokens', label: 'Token ceiling', hint: 'Tokens of the app only. Empty means no ceiling.', wrong: 'Enter a whole number above 0.', fits: (x) => whole(x) && x > 0 },
  { name: 'case_limit', label: 'Most cases to run', hint: 'For a quick try. A partial run rarely passes a release gate. Empty means all.', wrong: 'Enter a whole number above 0.', fits: (x) => whole(x) && x > 0 },
]
const OPTIONAL: Name[] = ['max_cost_usd', 'max_tokens', 'case_limit']

/** Random text. crypto.randomUUID would need HTTPS, which a server on a local network may not have. */
const newKey = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('')

function Form({ versions, configs }: { versions: { id: string; label: string }[]; configs: Schema<'VersionedOut'>[] }) {
  const api = useApi()
  const { project } = useProject()
  const client = useQueryClient()
  const navigate = useNavigate()
  const [search] = useSearchParams()
  const asked = (name: string, known: { id: string }[]) => known.find((x) => x.id === search.get(name))?.id ?? ''
  const [dataset, setDataset] = useState(() => asked('dataset', versions))
  const [config, setConfig] = useState(() => asked('config', configs))
  const [limits, setLimits] = useState<Record<Name, string>>({
    concurrency: String(DEFAULT_LIMITS.concurrency), timeout_s: String(DEFAULT_LIMITS.timeout_s), max_retries: String(DEFAULT_LIMITS.max_retries),
    max_cost_usd: '', max_tokens: '', case_limit: '',
  })
  const [tried, setTried] = useState(false)
  // The same request keeps its key, so a double click or a second try after a lost reply cannot start a second run.
  const sent = useRef({ body: '', key: '' })
  const start = useMutation({
    mutationFn: (body: Schema<'RunIn'>) => {
      const text = JSON.stringify(body)
      if (sent.current.body !== text) sent.current = { body: text, key: newKey() }
      return api.post('/runs', { body, headers: { 'Idempotency-Key': sent.current.key } })
    },
    onSuccess: (run) => {
      void client.invalidateQueries({ queryKey: [project.id, '/runs'] })
      void navigate(`/p/${project.id}/runs/${run.id}`)
    },
  })
  const wrong = ({ name, fits, wrong: message }: Limit) => {
    const text = limits[name].trim()
    return (text || !OPTIONAL.includes(name)) && !fits(toNumber(text)) ? message : undefined
  }
  const number = (name: Name) => (limits[name].trim() ? toNumber(limits[name]) : null)
  const submit = (event: FormEvent) => {
    event.preventDefault()
    setTried(true)
    if (start.isPending || !dataset || !config || LIMITS.some(wrong)) return
    start.mutate({
      dataset_version_id: dataset,
      config_id: config,
      limits: {
        concurrency: toNumber(limits.concurrency), timeout_s: toNumber(limits.timeout_s), max_retries: toNumber(limits.max_retries),
        max_cost_usd: limits.max_cost_usd.trim() || null, max_tokens: number('max_tokens'), case_limit: number('case_limit'),
      },
    })
  }
  return (
    <form className="page-form" onSubmit={submit} noValidate>
      <div className="field-grid">
        <Field label="Dataset" hint="Only published versions can be run." error={tried && !dataset ? 'Choose a dataset.' : undefined}>
          {(p) => (
            <select {...p} value={dataset} onChange={(e) => setDataset(e.target.value)}>
              <option value="">Choose a dataset</option>
              {versions.map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}
            </select>
          )}
        </Field>
        <Field label="Configuration" hint="The app to test and how to score it." error={tried && !config ? 'Choose a configuration.' : undefined}>
          {(p) => (
            <select {...p} value={config} onChange={(e) => setConfig(e.target.value)}>
              <option value="">Choose a configuration</option>
              {configs.map((c) => <option key={c.id} value={c.id}>{`${c.name} v${c.version}`}</option>)}
            </select>
          )}
        </Field>
      </div>
      <fieldset>
        <legend>Limits</legend>
        <p className="hint">A run that reaches a ceiling stops early, and the cases it skipped are shown as skipped.</p>
        <div className="field-grid">
          {LIMITS.map((limit) => (
            <Field key={limit.name} label={limit.label} hint={limit.hint} error={(tried ? wrong(limit) : undefined) ?? fieldError(start.error, `limits.${limit.name}`)}>
              {(p) => <input {...p} inputMode="decimal" autoComplete="off" value={limits[limit.name]} onChange={(e) => setLimits({ ...limits, [limit.name]: e.target.value })} />}
            </Field>
          ))}
        </div>
      </fieldset>
      {start.isError && <ErrorNotice error={start.error} />}
      <div className="actions">
        <button type="submit" className="primary" disabled={start.isPending}>Start run</button>
        <Link className="button" to={`/p/${project.id}/runs`}>Cancel</Link>
      </div>
    </form>
  )
}

export function NewRunPage() {
  const { project, canWrite } = useProject()
  const datasets = useGet('/datasets', { query: { limit: 200 } })
  const configs = useGet('/configs', { query: { limit: 200 } })
  if (!canWrite) return <NotAllowed title="New run" />
  const error = datasets.error ?? configs.error
  const versions = datasets.data?.items.flatMap((d) => (d.versions ?? []).filter((v) => v.status === 'published').reverse()
    .map((v) => ({ id: v.id, label: `${d.name} v${v.number}, ${count(v.case_count)} cases` })))
  const ready = versions && configs.data
  const cut = datasets.data?.next_cursor || configs.data?.next_cursor
  return (
    <>
      <PageHeading title="New run" />
      {error && <ErrorNotice error={error} />}
      {!ready ? !error && <Loading what="datasets and configurations" /> : versions.length && configs.data.items.length ? (
        <>
          {cut && <p className="quiet">Only the first 200 datasets and the newest 200 configurations are listed.</p>}
          <Form versions={versions} configs={configs.data.items} />
        </>
      ) : (
        <>
          <p>A run needs a published dataset and a configuration. Still missing:</p>
          <ul>
            {!versions.length && <li><Link to={`/p/${project.id}/datasets`}>Import and publish a dataset</Link></li>}
            {!configs.data.items.length && <li><Link to={`/p/${project.id}/configs/new`}>Create a configuration</Link></li>}
          </ul>
        </>
      )}
    </>
  )
}
