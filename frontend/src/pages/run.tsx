import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import type { Schema } from '../api/client'
import { useApi, useGet, useGetPages, useProject } from '../api/queries'
import { RunStatus, SimulatedLabel, StatusLabel, statusText, type Status } from '../components/labels'
import { Dialog, EmptyState, ErrorNotice, Field, Loading, Missing, PageHeading, ShowMore, TableBox, isMissing } from '../components/ui'
import { count, ms, percent, rate, usd, when } from '../lib/format'
import { errorKind, evaluatorName, stopReason } from '../lib/names'

type Run = Schema<'RunDetail'>
type Metric = Schema<'EvaluatorMetric'>
type Row = Schema<'RunCaseRow'>
const REFRESH_MS = 2000
const WAITING_TOO_LONG_MS = 60_000
const isActive = (run: Run | undefined) => run?.status === 'queued' || run?.status === 'running'

/** Asks again every two seconds until the run has ended. */
export const useRun = (id: string) =>
  useGet('/runs/{run_id}', { path: { run_id: id } }, { refresh: (query) => (isActive(query.state.data) ? REFRESH_MS : false) })

const finished = (run: Run) => (run.progress.succeeded ?? 0) + (run.progress.app_failed ?? 0) + (run.progress.skipped ?? 0)
interface Provenance { dataset: { name: string; version: number; split: string }; config: { name: string; version: number } }

function CancelRun({ run, onClose }: { run: Run; onClose: () => void }) {
  const api = useApi()
  const { project } = useProject()
  const client = useQueryClient()
  const cancel = useMutation({
    mutationFn: () => api.post('/runs/{run_id}/cancel', { path: { run_id: run.id } }),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: [project.id, '/runs/{run_id}'] })
      onClose()
    },
  })
  return (
    <Dialog title="Cancel this run?" onClose={onClose}>
      <p>Cases already finished keep their results. The rest are skipped, and a cancelled run cannot continue.</p>
      {cancel.isError && <ErrorNotice error={cancel.error} />}
      <div className="actions">
        <button type="button" className="danger" disabled={cancel.isPending} onClick={() => cancel.mutate()}>Cancel run</button>
        <button type="button" onClick={onClose}>Keep running</button>
      </div>
    </Dialog>
  )
}

function Notices({ run, checkedAt }: { run: Run; checkedAt: number }) {
  const { cases_total, dataset_cases } = run.summary
  const stuck = run.status === 'queued' && checkedAt - Date.parse(run.created_at) > WAITING_TOO_LONG_MS
  return (
    <>
      {isActive(run) && (
        <label className="progress">
          {`${count(finished(run))} of ${count(run.progress.total)} cases finished`}
          <progress max={run.progress.total || 1} value={finished(run)} />
        </label>
      )}
      {stuck && (
        <div className="notice">
          <p>This run has waited for over a minute. The worker may not be running. Start it with:</p>
          <pre>docker compose up -d worker</pre>
        </div>
      )}
      {run.stop_reason && run.status === 'failed' && (
        <div className="notice notice-error">
          <p><strong>{stopReason(run.stop_reason)}</strong> The cases finished before that are below.</p>
          {run.error && <p className="quiet">{run.error}</p>}
        </div>
      )}
      {cases_total < dataset_cases && (
        <p className="notice">{`This run was limited: it ran ${count(cases_total)} of the dataset's ${count(dataset_cases)} cases.`}</p>
      )}
    </>
  )
}

function Facts({ summary }: { summary: Run['summary'] }) {
  const facts = [
    ['Answered', rate(summary.succeeded, summary.cases_total)],
    ['App failures', count(summary.app_failed)],
    ['Skipped', count(summary.skipped)],
    ['Latency p50', ms(summary.p50_ms)],
    ['Latency p95', ms(summary.p95_ms)],
    ['Tokens in / out', `${count(summary.input_tokens)} / ${count(summary.output_tokens)}`],
    ['Estimated app cost', usd(summary.app_cost_usd)],
    ['Estimated judge cost', usd(summary.judge_cost_usd)],
  ]
  return <dl className="facts">{facts.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
}

/** Moves to the case list, for links above it that filter it. */
const toCases = () => {
  const heading = document.getElementById('cases')
  heading?.focus({ preventScroll: true })
  heading?.scrollIntoView({ block: 'start' })
}

const applicable = (m: Metric) => m.passed + m.failed + m.errors + m.missing

/** One evaluator's cases as one bar. The table beside it holds the same numbers, so screen readers skip it. */
function OutcomeBar({ metric }: { metric: Metric }) {
  const parts = [['pass', metric.passed], ['fail', metric.failed], ['error', metric.errors], ['missing', metric.missing]] as const
  return (
    <div className="bar" aria-hidden="true">
      {parts.map(([status, n]) => n > 0 && (
        <span key={status} className={`bar-${status}`} style={{ flexGrow: n }} title={`${statusText(status)}: ${n} of ${applicable(metric)}`} />
      ))}
    </div>
  )
}

function Evaluators({ summary }: { summary: Run['summary'] }) {
  return (
    <TableBox label="Results by evaluator">
      <table>
        <thead>
          <tr>
            <th>Evaluator</th><th><span className="unseen">Share of cases</span></th><th className="number">Passed</th>
            <th className="number">Pass rate</th><th className="number">Failed</th><th className="number">Evaluation errors</th>
            <th className="number">Not scored</th><th className="number">Not applicable</th><th className="number">Coverage</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(summary.evaluators).map(([name, m]) => (
            <tr key={name}>
              <th scope="row">{evaluatorName(name)}</th>
              <td className="bar-cell"><OutcomeBar metric={m} /></td>
              <td className="number">{rate(m.passed, m.passed + m.failed)}</td>
              <td className="number">{percent(m.pass_rate)}</td>
              <td className="number">
                {m.failed ? (
                  <Link to={`?evaluator=${name}&result=fail`} onClick={toCases} aria-label={`${m.failed} failed ${evaluatorName(name)} cases`}>{count(m.failed)}</Link>
                ) : 0}
              </td>
              <td className="number">{count(m.errors)}</td>
              <td className="number">{count(m.missing)}</td>
              <td className="number">{count(m.not_applicable)}</td>
              <td className="number">{rate(m.passed + m.failed, applicable(m))}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableBox>
  )
}

function Tags({ summary }: { summary: Run['summary'] }) {
  const tags = Object.entries(summary.by_tag)
  const names = Object.keys(summary.evaluators)
  if (!tags.length) return null
  return (
    <details>
      <summary>Results by tag</summary>
      <TableBox label="Results by tag">
        <table aria-label="Results by tag">
          <thead><tr><th>Tag</th><th className="number">Cases</th>{names.map((n) => <th key={n} className="number">{evaluatorName(n)}</th>)}</tr></thead>
          <tbody>
            {tags.map(([tag, slice]) => (
              <tr key={tag}>
                <th scope="row"><Link to={`?tag=${encodeURIComponent(tag)}`} onClick={toCases}>{tag}</Link></th>
                <td className="number">{count(slice.cases_total)}</td>
                {names.map((n) => {
                  const m = slice.evaluators[n]
                  return <td key={n} className="number">{m && applicable(m) ? rate(m.passed, m.passed + m.failed) : 'Not applicable'}</td>
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </TableBox>
    </details>
  )
}

const APP_STATUSES = ['succeeded', 'app_failed', 'skipped', 'pending', 'running'] as const
const RESULTS = ['fail', 'error', 'missing', 'pass', 'not_applicable'] as const
const FILTERS = ['tag', 'status', 'evaluator', 'result'] as const

function Outcome({ row, evaluators }: { row: Row; evaluators: string[] }) {
  if (row.status === 'pending' || row.status === 'running') return <span className="quiet">Not finished</span>
  const named = (status: string) => evaluators.filter((n) => (row.results[n] ?? 'missing') === status).map(evaluatorName)
  const problems = (['fail', 'error', 'missing'] as const).map((s) => [s, named(s)] as const).filter(([, names]) => names.length)
  if (!problems.length) return <StatusLabel status="pass" text={named('pass').length ? 'All passed' : 'Nothing applied'} />
  return <ul className="lines">{problems.map(([s, names]) => <li key={s}><StatusLabel status={s} text={`${statusText(s)}:`} /> {names.join(', ')}</li>)}</ul>
}

function Cases({ run }: { run: Run }) {
  const [search, setSearch] = useSearchParams()
  const filters = Object.fromEntries(FILTERS.map((name) => [name, search.get(name) || undefined]))
  const evaluators = Object.keys(run.summary.evaluators)
  const list = useGetPages(
    '/runs/{run_id}/cases',
    { path: { run_id: run.id }, query: { ...filters, limit: 100 } as { limit: number } },
    { version: `${run.status} ${finished(run)}` },
  )
  const choose = (changes: Partial<Record<(typeof FILTERS)[number], string>>) => {
    const next = Object.entries({ ...filters, ...changes }).filter((e): e is [string, string] => Boolean(e[1]))
    setSearch(next, { replace: true, preventScrollReset: true })
  }
  const filtered = Object.values(filters).some(Boolean)
  const clear = <button type="button" onClick={() => setSearch([], { replace: true })}>Clear filters</button>
  const select = (label: string, name: (typeof FILTERS)[number], options: (readonly [string, string])[], extra = {}) => (
    <Field label={label}>
      {(p) => (
        <select {...p} value={filters[name] ?? ''} onChange={(e) => choose({ [name]: e.target.value })} {...extra}>
          {(name !== 'result' || !filters.evaluator) && <option value="">All</option>}
          {options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
        </select>
      )}
    </Field>
  )
  const { matched = 0, total = 0 } = list.first ?? {}
  const shown = list.items?.length ?? 0
  return (
    <section aria-labelledby="cases">
      <h2 id="cases" tabIndex={-1}>Cases</h2>
      <div className="filters">
        {select('Tag', 'tag', Object.keys(run.summary.by_tag).map((t) => [t, t]))}
        {select('App', 'status', APP_STATUSES.map((s) => [s, statusText(s)]))}
        {select('Evaluator', 'evaluator', evaluators.map((n) => [n, evaluatorName(n)]), {
          onChange: (e: { target: { value: string } }) =>
            choose({ evaluator: e.target.value, result: e.target.value && (filters.result ?? 'fail') }),
        })}
        {select('Result', 'result', RESULTS.map((s) => [s, statusText(s)]), { disabled: !filters.evaluator })}
        {filtered && clear}
      </div>
      {list.isPending && <Loading what="cases" />}
      {list.isError && <ErrorNotice error={list.error} onRetry={() => list.refetch()} />}
      {list.first && (
        <p className="quiet" role="status">
          {shown < matched ? `Showing ${count(shown)} of ${count(matched)} matching cases` : `Showing ${count(matched)} of ${count(total)}`}
        </p>
      )}
      {list.first && !shown && <EmptyState title={filtered ? 'No cases match these filters' : 'This run has no cases'}>{filtered && clear}</EmptyState>}
      {list.items && shown > 0 && (
        <TableBox label="Cases">
          <table>
            <thead><tr><th>Case</th><th>Result</th><th>App</th><th>Tags</th><th className="number">Latency</th></tr></thead>
            <tbody>
              {list.items.map((c) => (
                <tr key={c.run_case_id}>
                  <th scope="row">{c.case_id}</th>
                  <td><Outcome row={c} evaluators={evaluators} /></td>
                  <td><StatusLabel status={c.status as Status} text={c.error_kind ? `App failed (${errorKind(c.error_kind)})` : undefined} /></td>
                  <td className="tags">{c.tags.map((t) => <span key={t} className="tag">{t}</span>)}</td>
                  <td className="number">{ms(c.latency_ms)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      )}
      <ShowMore list={list} />
    </section>
  )
}

export function RunPage() {
  const { runId = '' } = useParams()
  const { canWrite } = useProject()
  const [cancelling, setCancelling] = useState(false)
  const loaded = useRun(runId)
  const run = loaded.data
  if (!run) {
    if (isMissing(loaded.error)) return <Missing what="Run" />
    return loaded.error ? <ErrorNotice error={loaded.error} onRetry={() => loaded.refetch()} /> : <Loading what="the run" />
  }
  const { config, dataset } = run.provenance as unknown as Provenance
  return (
    <>
      <PageHeading title={`${config.name} v${config.version}`}>
        <RunStatus status={run.status} cancelling={run.cancel_requested} />
        {run.summary.simulated && <SimulatedLabel />}
        {canWrite && isActive(run) && !run.cancel_requested && (
          <div className="actions"><button type="button" onClick={() => setCancelling(true)}>Cancel run</button></div>
        )}
      </PageHeading>
      <p className="quiet">
        Tested on <span className="strong">{`${dataset.name} v${dataset.version} (${dataset.split})`}</span>, started {when(run.created_at)}
      </p>
      {loaded.isError && <ErrorNotice error={loaded.error} onRetry={() => loaded.refetch()} />}
      <Notices run={run} checkedAt={loaded.dataUpdatedAt} />
      <Facts summary={run.summary} />
      <section aria-labelledby="results">
        <h2 id="results">Results</h2>
        <Evaluators summary={run.summary} />
        <Tags summary={run.summary} />
      </section>
      <Cases run={run} />
      {cancelling && <CancelRun run={run} onClose={() => setCancelling(false)} />}
    </>
  )
}
