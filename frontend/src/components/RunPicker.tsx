import type { Schema } from '../api/client'
import { useGet } from '../api/queries'
import { runName, type Run } from '../api/runs'
import { when } from '../lib/format'
import { RUN_STATUSES, statusText } from './labels'
import { Field } from './ui'

type Item = Schema<'RunListItem'>
/** The newest runs, all or for one dataset version. */
export const useRunList = (datasetVersionId?: string, enabled = true) =>
  useGet('/runs', { query: { dataset_version_id: datasetVersionId, limit: 200 } }, { enabled })

export const itemName = (r: Item) => `${r.config.name} v${r.config.version}, ${when(r.created_at)}`
const optionText = (r: Item, withDataset: boolean) =>
  [itemName(r), withDataset && `on ${r.dataset.name} v${r.dataset.version}`, r.status !== 'completed' && statusText(RUN_STATUSES[r.status] ?? 'queued')]
    .filter(Boolean).join(', ')

/** Picks a run. With a dataset version, only runs that can be compared case by case are offered. */
export function RunPicker({ label, hint, value, chosen, datasetVersionId, except, disabled, required, onChange }: {
  label: string
  hint?: string
  value: string
  chosen?: Run // the run behind `value`, which may be older than the list goes back
  datasetVersionId?: string
  except?: string
  disabled?: boolean
  required?: boolean
  onChange: (id: string) => void
}) {
  const runs = useRunList(datasetVersionId, !disabled)
  const items = (runs.data?.items ?? []).filter((r) => r.id !== except)
  const unlisted = chosen && !items.some((r) => r.id === value)
  const notes = [hint, runs.data?.next_cursor && 'Only the newest 200 runs are listed.', runs.error?.message].filter(Boolean).join(' ')
  return (
    <Field label={label} hint={notes || undefined}>
      {(p) => (
        <select {...p} disabled={disabled} required={required} value={value} onChange={(e) => onChange(e.target.value)}>
          <option value="">Choose a run</option>
          {unlisted && <option value={value}>{`${runName(chosen)}, ${when(chosen.created_at)}`}</option>}
          {items.map((r) => <option key={r.id} value={r.id}>{optionText(r, !datasetVersionId)}</option>)}
        </select>
      )}
    </Field>
  )
}
