import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import type { Schema } from '../api/client'
import { useGetPages, useProject } from '../api/queries'
import { SimulatedLabel, StatusLabel } from '../components/labels'
import { EmptyState, ErrorNotice, Field, Loading, PageHeading, ShowMore, TableBox } from '../components/ui'
import { MISSING, ms, tokens, when } from '../lib/format'

const HOUR = 3_600_000
const PERIODS: Record<string, [string, number]> = {
  hour: ['In the last hour', HOUR],
  day: ['In the last 24 hours', 24 * HOUR],
  week: ['In the last 7 days', 7 * 24 * HOUR],
}
export const traceStatus = (trace: Pick<Schema<'TraceRow'>, 'status'>) => (trace.status === 'error' ? 'trace_error' : 'trace_ok')

export function TracesPage() {
  const { project } = useProject()
  const [search, setSearch] = useSearchParams()
  const [opened] = useState(Date.now) // Fixed, so the same filter keeps asking the same question.
  const status = search.get('status') ?? ''
  const since = search.get('since') ?? ''
  const period = PERIODS[since]
  const traces = useGetPages('/traces', {
    query: {
      status: (status || undefined) as 'ok' | 'error' | undefined,
      since: period && new Date(opened - period[1]).toISOString(),
    },
  })
  const choose = (name: string, value: string) => {
    const next = new URLSearchParams(search)
    if (value) next.set(name, value)
    else next.delete(name)
    setSearch(next, { replace: true, preventScrollReset: true })
  }
  return (
    <>
      <PageHeading title="Traces" />
      <div className="filters">
        <Field label="Status">
          {(p) => (
            <select {...p} value={status} onChange={(e) => choose('status', e.target.value)}>
              <option value="">All</option><option value="ok">Finished</option><option value="error">Had an error</option>
            </select>
          )}
        </Field>
        <Field label="Started">
          {(p) => (
            <select {...p} value={period ? since : ''} onChange={(e) => choose('since', e.target.value)}>
              <option value="">Any time</option>
              {Object.entries(PERIODS).map(([value, [text]]) => <option key={value} value={value}>{text}</option>)}
            </select>
          )}
        </Field>
      </div>
      {traces.isPending && <Loading what="traces" />}
      {traces.isError && <ErrorNotice error={traces.error} onRetry={() => traces.refetch()} />}
      {traces.items?.length === 0 && (status || period ? (
        <EmptyState title="No traces match these filters"><p>Choose another status or a longer time.</p></EmptyState>
      ) : (
        <EmptyState title="No traces yet">
          <p>A trace records the steps your app took to answer. Every run stores one per case, and your app can send its own to:</p>
          <pre>POST /traces</pre>
        </EmptyState>
      ))}
      {traces.items && traces.items.length > 0 && (
        <TableBox label="Traces">
          <table>
            <thead><tr><th>Trace</th><th>Status</th><th>Started</th><th className="number">Took</th><th>Model</th><th className="number">Tokens in / out</th></tr></thead>
            <tbody>
              {traces.items.map((t) => (
                <tr key={t.id}>
                  <th scope="row">
                    <Link to={`/p/${project.id}/traces/${t.id}`}>{t.name}</Link>
                    <p className="quiet small">{t.trace_id}</p>
                  </th>
                  <td><StatusLabel status={traceStatus(t)} />{t.simulated && <div><SimulatedLabel /></div>}</td>
                  <td>{when(t.started_at)}</td>
                  <td className="number">{ms(t.duration_ms)}</td>
                  <td>{t.model ?? MISSING}</td>
                  <td className="number">{tokens(t.usage)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      )}
      <ShowMore list={traces} />
    </>
  )
}
