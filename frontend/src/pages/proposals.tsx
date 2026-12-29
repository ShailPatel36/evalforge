import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import type { Schema } from '../api/client'
import { useRefreshDatasets } from '../api/datasets'
import { useApi, useGet, useGetPages, useProject } from '../api/queries'
import { StatusLabel, statusText } from '../components/labels'
import { PlainText, PlainValue } from '../components/PlainText'
import { Dialog, EmptyState, ErrorNotice, Facts, Field, Loading, Missing, PageHeading, Part, ShowMore, TableBox, isMissing } from '../components/ui'
import { when } from '../lib/format'
import { myName, rememberMyName } from '../lib/my-name'

type Proposal = Schema<'ProposalOut'>
const STATUSES = ['proposed', 'approved', 'rejected'] as const

export function ProposalsPage() {
  const { project } = useProject()
  const [search, setSearch] = useSearchParams()
  const asked = search.get('status')
  const status = asked === 'all' ? undefined : (STATUSES.find((s) => s === asked) ?? 'proposed')
  const list = useGetPages('/case-proposals', { query: { status } })
  const base = `/p/${project.id}/datasets`
  return (
    <>
      <p><Link to={base}>Back to datasets</Link></p>
      <PageHeading title="Proposed cases" />
      <div className="filters">
        <Field label="Status">
          {(p) => (
            <select {...p} value={status ?? 'all'} onChange={(e) => setSearch({ status: e.target.value }, { replace: true, preventScrollReset: true })}>
              {STATUSES.map((s) => <option key={s} value={s}>{statusText(s)}</option>)}
              <option value="all">All</option>
            </select>
          )}
        </Field>
      </div>
      {list.isPending && <Loading what="proposed cases" />}
      {list.isError && <ErrorNotice error={list.error} onRetry={() => list.refetch()} />}
      {list.items?.length === 0 && (
        <EmptyState title={status === 'proposed' ? 'Nothing waits for a decision' : 'None to show'}>
          <p>To turn a failure into a test, open the failed case or its trace and choose "Make this a test case".</p>
        </EmptyState>
      )}
      {list.items && list.items.length > 0 && (
        <TableBox label="Proposed cases">
          <table>
            <thead><tr><th>Case</th><th>Question</th><th>Dataset</th><th>Proposed</th><th>Status</th></tr></thead>
            <tbody>
              {list.items.map((p) => (
                <tr key={p.id}>
                  <th scope="row"><Link to={`${base}/proposals/${p.id}`}>{p.case.case_id}</Link></th>
                  <td className="reason"><PlainText text={p.case.input} /></td>
                  <td>{p.dataset_name}</td>
                  <td>{`${p.proposed_by}, ${when(p.created_at)}`}</td>
                  <td><StatusLabel status={p.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      )}
      <ShowMore list={list} />
    </>
  )
}

function useDecision(proposal: Proposal) {
  const client = useQueryClient()
  const { project } = useProject()
  const refreshDatasets = useRefreshDatasets()
  return (decided: Proposal, name: string) => {
    rememberMyName(name)
    client.setQueryData([project.id, '/case-proposals/{proposal_id}', { path: { proposal_id: proposal.id } }], decided)
    void client.invalidateQueries({ queryKey: [project.id, '/case-proposals'] })
    void refreshDatasets()
  }
}

function RejectDialog({ proposal, name, onClose }: { proposal: Proposal; name: string; onClose: () => void }) {
  const api = useApi()
  const decided = useDecision(proposal)
  const [reason, setReason] = useState('')
  const [tried, setTried] = useState(false)
  const reject = useMutation({
    mutationFn: () => api.post('/case-proposals/{proposal_id}/reject', { path: { proposal_id: proposal.id }, body: { decided_by: name, decision_note: reason.trim() } }),
    onSuccess: (done) => { onClose(); decided(done, name) },
  })
  const submit = (event: FormEvent) => {
    event.preventDefault()
    setTried(true)
    if (!reject.isPending && reason.trim()) reject.mutate()
  }
  return (
    <Dialog title="Reject this case?" onClose={onClose}>
      <form onSubmit={submit} noValidate>
        <p>It does not enter the dataset. The proposal and your reason are kept.</p>
        <Field label="Reason" error={tried && !reason.trim() ? 'Give the reason.' : undefined}>
          {(p) => <textarea {...p} rows={3} maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} />}
        </Field>
        {reject.isError && <ErrorNotice error={reject.error} />}
        <div className="actions">
          <button type="submit" className="primary" disabled={reject.isPending}>Reject</button>
          <button type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  )
}

function Decide({ proposal }: { proposal: Proposal }) {
  const api = useApi()
  const decided = useDecision(proposal)
  const refreshDatasets = useRefreshDatasets()
  const datasets = useGet('/datasets', { query: { name: proposal.dataset_name } })
  const versions = datasets.data?.items.find((d) => d.id === proposal.dataset_id)?.versions ?? []
  const drafts = versions.filter((v) => v.status === 'draft').reverse() // newest first
  const newest = versions.at(-1)
  const [chosen, setChosen] = useState('')
  const [name, setName] = useState(myName)
  const [tried, setTried] = useState(false)
  const [rejecting, setRejecting] = useState(false)
  const version = drafts.find((v) => v.id === chosen) ?? drafts[0]
  const clone = useMutation({
    mutationFn: (id: string) => api.post('/dataset-versions/{version_id}/clone', { path: { version_id: id } }),
    onSuccess: () => refreshDatasets(),
  })
  const approve = useMutation({
    mutationFn: (id: string) => api.post('/case-proposals/{proposal_id}/approve', { path: { proposal_id: proposal.id }, body: { version_id: id, decided_by: name.trim() } }),
    onSuccess: (done) => decided(done, name.trim()),
  })
  const signed = () => { setTried(true); return name.trim() !== '' }
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (signed() && version && !approve.isPending) approve.mutate(version.id)
  }
  if (!datasets.data) return datasets.error ? <ErrorNotice error={datasets.error} onRetry={() => datasets.refetch()} /> : <Loading what="the dataset" />
  return (
    <Part title="Decision">
      <form className="page-form narrow" onSubmit={submit} noValidate>
        {version ? (
          <Field label="Add it to" hint="Only drafts can take new cases.">
            {(p) => (
              <select {...p} value={version.id} onChange={(e) => setChosen(e.target.value)}>
                {drafts.map((v) => <option key={v.id} value={v.id}>{`${proposal.dataset_name} v${v.number}`}</option>)}
              </select>
            )}
          </Field>
        ) : (
          <>
            <p>{`${proposal.dataset_name} has no draft, and published versions never change.${newest ? '' : ' Import a file into it first.'}`}</p>
            {newest && (
              <div className="actions">
                <button type="button" disabled={clone.isPending} onClick={() => clone.mutate(newest.id)}>{`Clone ${proposal.dataset_name} v${newest.number} to a new draft`}</button>
              </div>
            )}
          </>
        )}
        <Field label="Your name" error={tried && !name.trim() ? 'Enter your name.' : undefined}>
          {(p) => <input {...p} maxLength={100} autoComplete="off" value={name} onChange={(e) => setName(e.target.value)} />}
        </Field>
        {clone.isError && <ErrorNotice error={clone.error} />}
        {approve.isError && <ErrorNotice error={approve.error} />}
        <div className="actions">
          {version && <button type="submit" className="primary" disabled={approve.isPending}>Approve</button>}
          <button type="button" onClick={() => { if (signed()) setRejecting(true) }}>Reject</button>
        </div>
      </form>
      {rejecting && <RejectDialog proposal={proposal} name={name.trim()} onClose={() => setRejecting(false)} />}
    </Part>
  )
}

function Decided({ proposal }: { proposal: Proposal }) {
  const { project } = useProject()
  return (
    <Part title="Decision">
      <p>{`${statusText(proposal.status)} by ${proposal.decided_by}, ${when(proposal.decided_at)}`}</p>
      {proposal.decision_note && <PlainText text={proposal.decision_note} />}
      {proposal.version_id && <p>Added to <Link to={`/p/${project.id}/datasets/versions/${proposal.version_id}`}>{`${proposal.dataset_name} v${proposal.version_number}`}</Link></p>}
    </Part>
  )
}

export function ProposalPage() {
  const { proposalId = '' } = useParams()
  const { project, canWrite } = useProject()
  const loaded = useGet('/case-proposals/{proposal_id}', { path: { proposal_id: proposalId } })
  const proposal = loaded.data
  if (!proposal) {
    if (isMissing(loaded.error)) return <Missing what="Proposed case" />
    return loaded.error ? <ErrorNotice error={loaded.error} onRetry={() => loaded.refetch()} /> : <Loading what="the proposed case" />
  }
  const { case: given } = proposal
  const extras: [string, unknown][] = [
    ['Reference documents', given.reference_context?.length ? given.reference_context : null],
    ['Expected tool calls', given.expected_tool_calls],
    ['Metadata', Object.keys(given.metadata ?? {}).length ? given.metadata : null],
  ]
  return (
    <>
      <p><Link to={`/p/${project.id}/datasets/proposals`}>Back to proposed cases</Link></p>
      <PageHeading title={`Proposed case ${given.case_id}`}><StatusLabel status={proposal.status} /></PageHeading>
      <Facts facts={[
        ['Dataset', proposal.dataset_name],
        ['Proposed by', `${proposal.proposed_by}, ${when(proposal.created_at)}`],
        ['Difficulty', given.difficulty ?? 'medium'],
        ['Tags', given.tags?.join(', ') || 'None'],
      ]} />
      <p><Link to={`/p/${project.id}/traces/${proposal.trace_id}`}>Open the trace</Link></p>
      {proposal.note && <Part title="Why it is worth testing"><PlainText text={proposal.note} /></Part>}
      <Part title="Question"><PlainText text={given.input} /></Part>
      <Part title="Expected answer">
        {given.expected_output == null ? <p>None given, so correctness cannot be judged.</p> : <PlainText text={given.expected_output} />}
      </Part>
      {extras.filter(([, value]) => value != null).map(([name, value]) => <Part key={name} title={name}><PlainValue value={value} /></Part>)}
      {proposal.status !== 'proposed' ? <Decided proposal={proposal} /> : canWrite ? <Decide proposal={proposal} /> : (
        <p>Your key can only read, so it cannot decide about this case.</p>
      )}
    </>
  )
}
