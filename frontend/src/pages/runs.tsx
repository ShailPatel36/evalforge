import { Link, useSearchParams } from 'react-router'
import type { Schema } from '../api/client'
import { useGetPages, useProject } from '../api/queries'
import { RUN_STATUSES, RunStatus, SimulatedLabel, StatusLabel, statusText } from '../components/labels'
import { EmptyState, ErrorNotice, Field, Loading, PageHeading, ShowMore, TableBox } from '../components/ui'
import { count, rate, when } from '../lib/format'
import { evaluatorName } from '../lib/names'

type Item = Schema<'RunListItem'>
type RunStatusName = Schema<'RunListItem'>['status'] & ('queued' | 'running' | 'completed' | 'failed' | 'cancelled')
const REFRESH_MS = 5000
const active = (run: Item) => run.status === 'queued' || run.status === 'running'

function Progress({ run }: { run: Item }) {
  const { total = 0, succeeded = 0, app_failed = 0, skipped = 0 } = run.progress
  if (!active(run)) return null
  return <p className="quiet">{`${count(succeeded + app_failed + skipped)} of ${count(total)} cases`}</p>
}

/** The two weakest evaluators. One with nothing scored comes first, because it needs attention most. */
function Weakest({ evaluators }: { evaluators: Item['evaluators'] }) {
  const share = ({ passed, scored }: Schema<'Scored'>) => (scored ? passed / scored : -1)
  const ordered = Object.entries(evaluators).sort(([, a], [, b]) => share(a) - share(b))
  return (
    <ul className="lines">
      {ordered.slice(0, 2).map(([name, { passed, scored }]) => (
        <li key={name}><span className="quiet">{evaluatorName(name)}</span> {rate(passed, scored)}</li>
      ))}
      {ordered.length > 2 && <li className="quiet">{`and ${ordered.length - 2} more`}</li>}
    </ul>
  )
}

export function RunsPage() {
  const { project, canWrite } = useProject()
  const [search, setSearch] = useSearchParams()
  const status = search.get('status') ?? ''
  const runs = useGetPages(
    '/runs',
    { query: { status: (status || undefined) as RunStatusName | undefined } },
    { refresh: (first) => (first?.items.some(active) ? REFRESH_MS : false) },
  )
  return (
    <>
      <PageHeading title="Runs">
        {canWrite && <Link className="button primary" to={`/p/${project.id}/runs/new`}>New run</Link>}
      </PageHeading>
      <div className="filters">
        <Field label="Status">
          {(p) => (
            <select {...p} value={status} onChange={(e) => setSearch(e.target.value ? { status: e.target.value } : {}, { replace: true })}>
              <option value="">All</option>
              {Object.entries(RUN_STATUSES).map(([value, name]) => <option key={value} value={value}>{statusText(name)}</option>)}
            </select>
          )}
        </Field>
      </div>
      {runs.isPending && <Loading what="runs" />}
      {runs.isError && <ErrorNotice error={runs.error} onRetry={() => runs.refetch()} />}
      {runs.items?.length === 0 && (status ? (
        <EmptyState title="No runs match this filter"><p>Choose another status to see this project's other runs.</p></EmptyState>
      ) : (
        <EmptyState title="No runs yet">
          <p>A run asks your app every question in a dataset and scores the answers.</p>
          {canWrite && (
            <>
              <Link className="button primary" to={`/p/${project.id}/runs/new`}>Start a run</Link>
              <p>Or start one from the command line:</p>
              <pre>evalforge run --config my-app.json --dataset-version ID</pre>
            </>
          )}
        </EmptyState>
      ))}
      {runs.items && runs.items.length > 0 && (
        <TableBox label="Runs">
          <table>
            <thead><tr><th>Version tested</th><th>Dataset</th><th>Status</th><th>Weakest results</th><th>Release gate</th><th>Started</th></tr></thead>
            <tbody>
              {runs.items.map((run) => (
                <tr key={run.id}>
                  <th scope="row"><Link to={`/p/${project.id}/runs/${run.id}`}>{`${run.config.name} v${run.config.version}`}</Link></th>
                  <td>{`${run.dataset.name} v${run.dataset.version}`}</td>
                  <td><RunStatus status={run.status} /><Progress run={run} /></td>
                  <td><Weakest evaluators={run.evaluators} />{run.simulated && <SimulatedLabel />}</td>
                  <td>{run.gate ? <StatusLabel status={run.gate === 'pass' ? 'gate_pass' : 'gate_fail'} /> : <span className="quiet">Not checked</span>}</td>
                  <td>{when(run.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      )}
      <ShowMore list={runs} />
    </>
  )
}
