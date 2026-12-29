import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import type { Schema } from '../api/client'
import { useGet, useProject } from '../api/queries'
import { isActive, provenance, runName, useRun, type Run } from '../api/runs'
import { IntervalBar } from '../components/IntervalBar'
import { SimulatedLabel, StatusLabel, type Status } from '../components/labels'
import { PlainText } from '../components/PlainText'
import { RunPicker, itemName, useRunList } from '../components/RunPicker'
import { ErrorNotice, Facts, Loading, PageHeading, Part, TableBox } from '../components/ui'
import { MISSING, count, points, range, rate, times } from '../lib/format'
import { evaluatorName, excludedReason } from '../lib/names'

type Comparison = Schema<'Comparison'>
type Delta = Schema<'MetricDelta'>
const FIRST = 50

const share = (value: number | null, pairs: number) => (value === null ? MISSING : rate(Math.round(value * pairs), pairs))

function Metrics({ metrics }: { metrics: Delta[] }) {
  const reach = Math.max(0, ...metrics.flatMap((m) => [m.ci_low, m.ci_high, m.delta].map((x) => Math.abs(x ?? 0))))
  return (
    <TableBox label="Change by evaluator">
      <table>
        <thead>
          <tr>
            <th>Evaluator</th><th>Verdict</th><th className="number">Baseline</th><th className="number">Candidate</th><th className="number">Change</th>
            <th>95% interval, in points</th><th>Cases</th>
          </tr>
        </thead>
        <tbody>
          {metrics.map((m) => (
            <tr key={m.name}>
              <th scope="row">{evaluatorName(m.name)}</th>
              <td className="verdict"><StatusLabel status={m.verdict as Status} />{m.note && <p className="quiet small">{m.note}</p>}</td>
              <td className="number">{share(m.baseline, m.pairs)}</td>
              <td className="number">{share(m.candidate, m.pairs)}</td>
              <td className="number">{points(m.delta)}</td>
              <td className="interval-cell">
                {m.delta !== null && m.ci_low !== null && m.ci_high !== null ? (
                  <><IntervalBar low={m.ci_low} delta={m.delta} high={m.ci_high} reach={reach} /><span aria-hidden="true">{range(m.ci_low, m.ci_high)}</span></>
                ) : MISSING}
              </td>
              <td className="roomy">{m.pairs ? `${count(m.wins)} better, ${count(m.losses)} worse, ${count(m.ties)} same` : 'None compared'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableBox>
  )
}

function Regressions({ result }: { result: Comparison }) {
  const { project } = useProject()
  const [all, setAll] = useState(false)
  const { regressions } = result
  if (!regressions.length) return <p>No case that passed before fails now.</p>
  const shown = all ? regressions : regressions.slice(0, FIRST)
  const to = (run: string, runCase: string) => `/p/${project.id}/runs/${run}/cases/${runCase}`
  return (
    <>
      <TableBox label="Cases that got worse">
        <table>
          <thead><tr><th>Case</th><th>What got worse</th><th>Reason</th><th>Before</th></tr></thead>
          <tbody>
            {shown.map((r) => (
              <tr key={`${r.case_id} ${r.evaluator}`}>
                <th scope="row">
                  <Link to={to(result.candidate_run_id, r.candidate_run_case_id)}>{r.case_id}</Link>
                  {r.critical && <> <span className="tag">critical</span></>}
                </th>
                <td>{r.evaluator === 'app' ? 'The app' : evaluatorName(r.evaluator)}</td>
                <td className="reason roomy"><PlainText text={r.rationale} /></td>
                <td><Link to={to(result.baseline_run_id, r.baseline_run_case_id)} aria-label={`Baseline answer for ${r.case_id}`}>Baseline answer</Link></td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableBox>
      {shown.length < regressions.length && (
        <button type="button" onClick={() => setAll(true)}>{`Show all ${count(regressions.length)}`}</button>
      )}
    </>
  )
}

function Result({ baseline, candidate }: { baseline: Run; candidate: Run }) {
  const loaded = useGet('/comparisons', { query: { baseline: baseline.id, candidate: candidate.id } })
  const result = loaded.data
  if (!result) return loaded.error ? <ErrorNotice error={loaded.error} onRetry={() => loaded.refetch()} /> : <Loading what="the comparison" />
  const partial = [baseline, candidate].filter((r) => r.status !== 'completed')
  return (
    <>
      {partial.map((r) => (
        <p key={r.id} className="notice">{`${runName(r)} did not complete, so only the cases it finished are compared.`}</p>
      ))}
      <Facts facts={[
        ['Cases compared', count(result.paired_cases)],
        ['Left out', count(result.excluded.length)],
        ['Latency p95', times(result.p95_ratio, 'the baseline')],
      ]} />
      {result.excluded.length > 0 && (
        <details>
          <summary>Cases left out</summary>
          <TableBox label="Cases left out">
            <table>
              <thead><tr><th>Case</th><th>Reason</th></tr></thead>
              <tbody>{result.excluded.map((e) => <tr key={e.case_id}><th scope="row">{e.case_id}</th><td>{excludedReason(e.reason)}</td></tr>)}</tbody>
            </table>
          </TableBox>
        </details>
      )}
      <Part title="Change by evaluator">
        <p className="quiet">The middle line of each bar means no change. A bar that touches it could be chance.</p>
        <Metrics metrics={result.metrics} />
      </Part>
      <Part title="Cases that got worse"><Regressions result={result} /></Part>
    </>
  )
}

const datasetName = (run: Run) => `${provenance(run).dataset.name} v${provenance(run).dataset.version}`

function Mismatch({ baseline, candidate }: { baseline: Run; candidate: Run }) {
  const { project } = useProject()
  const list = useRunList(baseline.dataset_version_id)
  const others = (list.data?.items ?? []).filter((r) => r.id !== baseline.id && r.status !== 'queued' && r.status !== 'running').slice(0, 5)
  return (
    <div className="notice">
      <p>{`The baseline used ${datasetName(baseline)} and the candidate used ${datasetName(candidate)}. Runs of different dataset versions cannot be compared, because their cases do not match.`}</p>
      {others.length > 0 ? (
        <>
          <p>{`Compare ${runName(baseline)} with:`}</p>
          <ul className="lines">
            {others.map((r) => <li key={r.id}><Link to={`/p/${project.id}/compare?baseline=${baseline.id}&candidate=${r.id}`}>{itemName(r)}</Link></li>)}
          </ul>
        </>
      ) : list.error ? <ErrorNotice error={list.error} onRetry={() => list.refetch()} /> : list.isPending ? <Loading what="runs that can be compared" />
        : <p>{`No other finished run has used ${datasetName(baseline)} yet.`}</p>}
    </div>
  )
}

export function ComparePage() {
  const [search, setSearch] = useSearchParams()
  const baselineId = search.get('baseline') ?? ''
  const candidateId = search.get('candidate') ?? ''
  const [baseline, candidate] = [useRun(baselineId), useRun(candidateId)]
  const choose = (name: string, id: string) => {
    const next = new URLSearchParams(search)
    if (id) next.set(name, id)
    else next.delete(name)
    setSearch(next, { replace: true, preventScrollReset: true })
  }
  const [b, c] = [baseline.data, candidate.data]
  const same = b && c && b.dataset_version_id === c.dataset_version_id
  const waiting = [b, c].filter((r) => r !== undefined).filter(isActive)
  const failed = baseline.error ?? candidate.error
  return (
    <>
      <PageHeading title="Compare runs">
        {(b?.summary.simulated || c?.summary.simulated) && <SimulatedLabel />}
      </PageHeading>
      <div className="filters pickers">
        <RunPicker label="Baseline" value={baselineId} chosen={b} except={candidateId || undefined}
          datasetVersionId={baselineId ? undefined : c?.dataset_version_id} onChange={(id) => choose('baseline', id)} />
        <RunPicker label="Candidate" value={candidateId} chosen={c} except={baselineId || undefined}
          datasetVersionId={b?.dataset_version_id} disabled={!baselineId && !candidateId} onChange={(id) => choose('candidate', id)} />
      </div>
      {failed && <ErrorNotice error={failed} />}
      {!baselineId || !candidateId ? (
        <p>Choose the version you trust as the baseline, and the version you want to check as the candidate. Both must have run on the same dataset version.</p>
      ) : !b || !c ? !failed && <Loading what="both runs" /> : !same ? <Mismatch baseline={b} candidate={c} /> : waiting.length ? (
        waiting.map((r) => <p key={r.id} className="notice">{`${runName(r)} has not finished. The comparison appears here when it does.`}</p>)
      ) : <Result baseline={b} candidate={c} />}
    </>
  )
}
