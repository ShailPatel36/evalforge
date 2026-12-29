import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import type { Schema } from '../api/client'
import { useApi, useGet, useProject } from '../api/queries'
import { CaseFields, useCaseFields } from '../components/CaseFields'
import { ErrorNotice, Field, Loading, Missing, PageHeading, isMissing } from '../components/ui'
import { myName, rememberMyName } from '../lib/my-name'
import { NotAllowed } from './not-allowed'

const TITLE = 'Propose a test case'

function Form({ traceId, draft }: { traceId: string; draft: Schema<'CaseDraft'> }) {
  const api = useApi()
  const { project } = useProject()
  const client = useQueryClient()
  const navigate = useNavigate()
  const datasets = useGet('/datasets', { query: { limit: 200 } })
  const fields = useCaseFields(draft.case)
  const [dataset, setDataset] = useState(draft.dataset_id ?? '')
  const [note, setNote] = useState('')
  const [name, setName] = useState(myName)
  const [tried, setTried] = useState(false)
  const save = useMutation({
    mutationFn: (body: Schema<'ProposalIn'>) => api.post('/case-proposals', { body }),
    onSuccess: (made) => {
      rememberMyName(name.trim())
      void client.invalidateQueries({ queryKey: [project.id, '/case-proposals'] })
      void navigate(`/p/${project.id}/datasets/proposals/${made.id}`)
    },
  })
  const submit = (event: FormEvent) => {
    event.preventDefault()
    setTried(true)
    if (save.isPending || !fields.value || !dataset || !name.trim()) return
    save.mutate({ trace_id: traceId, dataset_id: dataset, case: fields.value, note: note.trim(), proposed_by: name.trim() })
  }
  if (!datasets.data) return datasets.error ? <ErrorNotice error={datasets.error} onRetry={() => datasets.refetch()} /> : <Loading what="datasets" />
  if (!datasets.data.items.length) return <p>There is no dataset to add a case to. <Link to={`/p/${project.id}/datasets`}>Create one</Link> first.</p>
  return (
    <form className="page-form narrow" onSubmit={submit} noValidate>
      <p>Check the question, and write what the app should have answered. The case enters the dataset once somebody approves it. Emails, phone numbers and card numbers are taken out when you save, and a case with a password or a key is refused.</p>
      <Field label="Dataset" error={tried && !dataset ? 'Choose a dataset.' : undefined}>
        {(p) => (
          <select {...p} value={dataset} onChange={(e) => setDataset(e.target.value)}>
            <option value="">Choose a dataset</option>
            {datasets.data.items.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
        )}
      </Field>
      <CaseFields fields={fields} tried={tried} refused={save.error} prefix="case." />
      <Field label="Why it is worth testing" hint="Optional. For the person who decides.">
        {(p) => <textarea {...p} rows={2} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />}
      </Field>
      <Field label="Your name" error={tried && !name.trim() ? 'Enter your name.' : undefined}>
        {(p) => <input {...p} maxLength={100} autoComplete="off" value={name} onChange={(e) => setName(e.target.value)} />}
      </Field>
      {save.isError && <ErrorNotice error={save.error} />}
      <div className="actions">
        <button type="submit" className="primary" disabled={save.isPending}>Propose this case</button>
        <Link className="button" to={`/p/${project.id}/traces/${traceId}`}>Cancel</Link>
      </div>
    </form>
  )
}

export function ProposeCasePage() {
  const { traceId = '' } = useParams()
  const { project, canWrite } = useProject()
  const draft = useGet('/traces/{trace_id}/case-draft', { path: { trace_id: traceId } }, { enabled: canWrite })
  if (!canWrite) return <NotAllowed title={TITLE} />
  if (isMissing(draft.error)) return <Missing what="Trace" />
  return (
    <>
      <p><Link to={`/p/${project.id}/traces/${traceId}`}>Back to the trace</Link></p>
      <PageHeading title={TITLE} />
      {draft.data ? <Form key={traceId} traceId={traceId} draft={draft.data} /> : draft.error ? <ErrorNotice error={draft.error} /> : <Loading what="the draft" />}
    </>
  )
}
