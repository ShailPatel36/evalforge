import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import type { Schema } from '../api/client'
import { useApi, useGet, useProject } from '../api/queries'
import { provenance, runName, useRun, type Run } from '../api/runs'
import { SimulatedLabel, StatusLabel } from '../components/labels'
import { RunPicker } from '../components/RunPicker'
import { Dialog, ErrorNotice, Facts, Field, Loading, Part, TableBox } from '../components/ui'
import { MISSING, count, when } from '../lib/format'
import { blockingFirst, describeCheck, needsBaseline, type Policy } from '../lib/gate'

type Decision = Schema<'GateOut'>
const GATE_RESULTS = '/runs/{run_id}/gate-results'
export const useDecisions = (run: Run | undefined, enabled: boolean) =>
  useGet(GATE_RESULTS, { path: { run_id: run?.id ?? '' }, query: { limit: 200 } }, { enabled: enabled && Boolean(run) })

function CheckGate({ run, onClose, onDone }: { run: Run; onClose: () => void; onDone: () => void }) {
  const api = useApi()
  const { project } = useProject()
  const client = useQueryClient()
  const policies = useGet('/gate-policies', { query: { limit: 200 } })
  const [policyId, setPolicyId] = useState('')
  const [baseline, setBaseline] = useState('')
  const [tried, setTried] = useState(false)
  const policy = policies.data?.items.find((p) => p.id === policyId)
  const wanted = policy ? needsBaseline(policy.body as Policy) : false
  const check = useMutation({
    mutationFn: () => api.post('/runs/{run_id}/gate', { path: { run_id: run.id }, body: { policy_id: policyId, baseline_run_id: baseline || null } }),
    onSuccess: async () => {
      void client.invalidateQueries({ queryKey: [project.id, '/runs'] })
      await client.invalidateQueries({ queryKey: [project.id, GATE_RESULTS] })
      onDone()
    },
  })
  const submit = (event: FormEvent) => {
    event.preventDefault()
    setTried(true)
    if (policyId && (baseline || !wanted)) check.mutate()
  }
  return (
    <Dialog title="Check the release gate" onClose={onClose}>
      {policies.isPending && <Loading what="policies" />}
      {policies.error && <ErrorNotice error={policies.error} onRetry={() => policies.refetch()} />}
      {policies.data?.items.length === 0 && (
        <>
          <p>A release policy sets the limits a run must meet. This project has none yet.</p>
          <div className="actions"><Link className="button primary" to={`/p/${project.id}/policies/new`}>Create a policy</Link></div>
        </>
      )}
      {policies.data && policies.data.items.length > 0 && (
        <form onSubmit={submit} noValidate>
          <Field label="Policy" error={tried && !policyId ? 'Choose a policy.' : undefined}>
            {(p) => (
              <select {...p} value={policyId} onChange={(e) => setPolicyId(e.target.value)}>
                <option value="">Choose a policy</option>
                {policies.data.items.map((x) => <option key={x.id} value={x.id}>{`${x.name} v${x.version}`}</option>)}
              </select>
            )}
          </Field>
          <RunPicker label={policy && !wanted ? 'Baseline (optional)' : 'Baseline'} value={baseline} datasetVersionId={run.dataset_version_id} except={run.id} onChange={setBaseline}
            error={tried && wanted && !baseline ? 'This policy limits how much worse a run may be, so choose the run to compare it with.' : undefined} />
          {check.isError && <ErrorNotice error={check.error} />}
          <div className="actions">
            <button type="submit" className="primary" disabled={check.isPending}>Check the gate</button>
            <button type="button" onClick={onClose}>Cancel</button>
          </div>
        </form>
      )}
    </Dialog>
  )
}

function DecisionView({ run, decision }: { run: Run; decision: Decision }) {
  const { project } = useProject()
  const policy = useGet('/gate-policies/{policy_id}', { path: { policy_id: decision.policy_id } })
  const baseline = useRun(decision.baseline_run_id ?? '')
  const { dataset } = provenance(run)
  const blocking = decision.checks.filter((c) => c.status !== 'pass').length
  const facts: [string, string][] = [
    ['Policy', policy.data ? `${policy.data.name} v${policy.data.version}` : policy.isError ? MISSING : 'Loading...'],
    ['Dataset', `${dataset.name} v${dataset.version}`],
    ['Candidate', runName(run)],
    ['Baseline', !decision.baseline_run_id ? 'None' : baseline.data ? runName(baseline.data) : baseline.isError ? MISSING : 'Loading...'],
  ]
  return (
    <>
      <div className="page-heading">
        <StatusLabel status={decision.passed ? 'gate_pass' : 'gate_fail'} />
        {decision.simulated && <SimulatedLabel />}
        <span className="quiet">{`Decided ${when(decision.created_at)}`}</span>
      </div>
      <p>{blocking ? `${count(blocking)} of ${count(decision.checks.length)} checks block this release.` : 'Every check passed.'}</p>
      <Facts facts={facts} />
      {decision.baseline_run_id && <p><Link to={`/p/${project.id}/compare?baseline=${decision.baseline_run_id}&candidate=${run.id}`}>Compare with the baseline case by case</Link></p>}
      {decision.checks.length > 0 && (
        <TableBox label="Gate checks">
          <table>
            <thead><tr><th>Check</th><th>Result</th><th className="number">Actual</th><th className="number">Limit</th><th>Reason</th></tr></thead>
            <tbody>
              {blockingFirst(decision.checks).map((check) => {
                const { title, actual, limit, reason } = describeCheck(check)
                return (
                  <tr key={check.name}>
                    <th scope="row">{title}</th>
                    <td><StatusLabel status={check.status === 'unavailable' ? 'unknown_blocks' : check.status} /></td>
                    <td className="number">{actual}</td>
                    <td className="number">{limit}</td>
                    <td className="wrap roomy">{reason}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </TableBox>
      )}
    </>
  )
}

export function GatePanel({ run, decisions, shown, onShow }: {
  run: Run
  decisions: ReturnType<typeof useDecisions>
  shown: Decision | undefined
  onShow: (id: string) => void
}) {
  const { canWrite } = useProject()
  const [checking, setChecking] = useState(false)
  const items = decisions.data?.items
  return (
    <Part title="Release gate" anchor="gate">
      {decisions.isPending && <Loading what="release decisions" />}
      {decisions.error && <ErrorNotice error={decisions.error} onRetry={() => decisions.refetch()} />}
      {items?.length === 0 && <p>This run has not been checked against a release policy.</p>}
      {items && items.length > 1 && shown && (
        <Field label="Decision">
          {(p) => (
            <select {...p} value={shown.id} onChange={(e) => onShow(e.target.value)}>
              {items.map((d, i) => <option key={d.id} value={d.id}>{`${when(d.created_at)}, ${d.passed ? 'passed' : 'blocked'}${i ? '' : ' (newest)'}`}</option>)}
            </select>
          )}
        </Field>
      )}
      {shown && <DecisionView key={shown.id} run={run} decision={shown} />}
      {canWrite && <button type="button" onClick={() => setChecking(true)}>{items?.length ? 'Check again' : 'Check the gate'}</button>}
      {checking && <CheckGate run={run} onClose={() => setChecking(false)} onDone={() => { onShow(''); setChecking(false) }} />}
    </Part>
  )
}
