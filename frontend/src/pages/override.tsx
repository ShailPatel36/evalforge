import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import type { Schema } from '../api/client'
import { useApi, useProject } from '../api/queries'
import { StatusLabel, statusText, type Status } from '../components/labels'
import { PlainText } from '../components/PlainText'
import { Dialog, ErrorNotice, Field } from '../components/ui'
import { when } from '../lib/format'
import { evaluatorName } from '../lib/names'

type Result = Schema<'ResultOut'>
type Override = Result['overrides'][number]
const MY_NAME = 'evalforge-my-name'

export function OverrideDialog({ result, onClose }: { result: Result; onClose: () => void }) {
  const api = useApi()
  const { project } = useProject()
  const client = useQueryClient()
  const now = result.overrides[0]?.status ?? result.status
  const choices = (['pass', 'fail'] as const).filter((s) => s !== now)
  const [status, setStatus] = useState<'pass' | 'fail'>(choices[0]!)
  const [reason, setReason] = useState('')
  const [author, setAuthor] = useState(() => localStorage.getItem(MY_NAME) ?? '')
  const [tried, setTried] = useState(false)
  const save = useMutation({
    mutationFn: () => api.post('/evaluation-results/{result_id}/overrides', {
      path: { result_id: result.id }, body: { status, reason: reason.trim(), author: author.trim() },
    }),
    onSuccess: async () => {
      localStorage.setItem(MY_NAME, author.trim())
      void client.invalidateQueries({ queryKey: [project.id, '/runs/{run_id}'] })
      await client.invalidateQueries({ queryKey: [project.id, '/run-cases/{run_case_id}'] })
      onClose()
    },
  })
  const submit = (event: FormEvent) => {
    event.preventDefault()
    setTried(true)
    if (!save.isPending && reason.trim() && author.trim()) save.mutate()
  }
  return (
    <Dialog title={`Override ${evaluatorName(result.name)}`} onClose={onClose}>
      <p>The original result and score stay, and the release gate keeps using them. Your view is shown beside them.</p>
      <form onSubmit={submit} noValidate>
        {choices.length === 1 ? <p>{`It counts as "${statusText(now as Status)}" now. Change it to "${statusText(status)}".`}</p> : (
          <Field label="It should be">
            {(p) => (
              <select {...p} value={status} onChange={(e) => setStatus(e.target.value as 'pass' | 'fail')}>
                {choices.map((s) => <option key={s} value={s}>{statusText(s)}</option>)}
              </select>
            )}
          </Field>
        )}
        <Field label="Reason" error={tried && !reason.trim() ? 'Give the reason.' : undefined}>
          {(p) => <textarea {...p} rows={3} maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} />}
        </Field>
        <Field label="Your name" error={tried && !author.trim() ? 'Enter your name.' : undefined}>
          {(p) => <input {...p} maxLength={100} autoComplete="off" value={author} onChange={(e) => setAuthor(e.target.value)} />}
        </Field>
        {save.isError && <ErrorNotice error={save.error} />}
        <div className="actions">
          <button type="submit" className="primary" disabled={save.isPending}>Save override</button>
          <button type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  )
}

const One = ({ item }: { item: Override }) => (
  <>
    <p><StatusLabel status={item.status} /> <span className="quiet small">{`Overridden by ${item.author}, ${when(item.created_at)}`}</span></p>
    <PlainText text={item.reason} />
  </>
)

/** The newest override counts. Earlier ones stay in reach. */
export function Overrides({ items }: { items: Override[] }) {
  const [newest, ...earlier] = items
  if (!newest) return null
  return (
    <div className="override">
      <One item={newest} />
      {earlier.length > 0 && (
        <details><summary>Earlier overrides</summary>{earlier.map((o) => <One key={o.created_at} item={o} />)}</details>
      )}
    </div>
  )
}
