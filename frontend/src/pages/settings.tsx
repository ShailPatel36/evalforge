import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import type { Schema } from '../api/client'
import { useApi, useGetPages, useProject, useSignedIn } from '../api/queries'
import { StatusLabel } from '../components/labels'
import { Dialog, ErrorNotice, Facts, Field, Loading, Missing, PageHeading, Part, ShowMore, TableBox, fieldError } from '../components/ui'
import { when } from '../lib/format'
import { APP_TYPES, ArchiveProject, type AppType } from './projects'

type Key = Schema<'ApiKeyInfo'>
type Scope = Key['scopes'][number]
const KEYS = '/projects/{project_id}/api-keys'
const SCOPES: Record<Scope, [string, string]> = {
  read: ['Read', 'See runs, results, datasets and traces.'],
  write: ['Write', 'Import datasets, start runs, save policies and check the gate.'],
  ingest: ['Send traces', 'Let an app send its own traces, and nothing else.'],
}
const keyName = (key: Key) => key.name || 'No name'

function useRefreshKeys() {
  const client = useQueryClient()
  const { project } = useProject()
  return () => client.invalidateQueries({ queryKey: [project.id, KEYS] })
}

function ShownOnce({ value, onClose }: { value: string; onClose: () => void }) {
  const [note, setNote] = useState('')
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value)
      setNote('Copied.')
    } catch {
      setNote('The browser did not allow copying. Select the key and copy it yourself.')
    }
  }
  return (
    <>
      <p>Copy the key and keep it somewhere safe. It is shown only now: EvalForge stores no copy, so a lost key has to be replaced.</p>
      <Field label="Your new key">{(p) => <input {...p} className="code" readOnly value={value} onFocus={(e) => e.target.select()} />}</Field>
      <p role="status">{note}</p>
      <div className="actions">
        <button type="button" className="primary" onClick={() => void copy()}>Copy</button>
        <button type="button" onClick={onClose}>Done</button>
      </div>
    </>
  )
}

function NewKey({ onClose }: { onClose: () => void }) {
  const api = useApi()
  const { project } = useProject()
  const refresh = useRefreshKeys()
  const [name, setName] = useState('')
  const [scopes, setScopes] = useState<Scope[]>([])
  const [tried, setTried] = useState(false)
  const create = useMutation({
    mutationFn: () => api.post(KEYS, { path: { project_id: project.id }, body: { name: name.trim(), scopes } }),
    gcTime: 0, // the key must not outlive this dialog
    onSuccess: () => { void refresh() },
  })
  const submit = (event: FormEvent) => {
    event.preventDefault()
    setTried(true)
    if (scopes.length) create.mutate()
  }
  if (create.data) return <Dialog title="Key created" onClose={onClose}><ShownOnce value={create.data.key} onClose={onClose} /></Dialog>
  return (
    <Dialog title="New key" onClose={onClose}>
      <form onSubmit={submit}>
        <Field label="Name" hint="Where it will be used, such as CI." error={fieldError(create.error, 'name')}>
          {(p) => <input {...p} maxLength={100} autoComplete="off" value={name} onChange={(e) => setName(e.target.value)} />}
        </Field>
        <fieldset className="choices" aria-describedby={tried && !scopes.length ? 'scopes-error' : undefined}>
          <legend>What it may do</legend>
          {Object.entries(SCOPES).map(([scope, [title, why]]) => (
            <label key={scope} className="check">
              <input type="checkbox" checked={scopes.includes(scope as Scope)}
                onChange={(e) => setScopes(e.target.checked ? [...scopes, scope as Scope] : scopes.filter((s) => s !== scope))} />
              <span><strong>{title}</strong> <span className="quiet">{why}</span></span>
            </label>
          ))}
          {tried && !scopes.length && <p className="field-error" id="scopes-error">Choose at least one.</p>}
        </fieldset>
        {create.isError && <ErrorNotice error={create.error} />}
        <div className="actions">
          <button type="submit" className="primary" disabled={create.isPending}>Create key</button>
          <button type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  )
}

function RevokeKey({ item, onClose }: { item: Key; onClose: () => void }) {
  const api = useApi()
  const { project } = useProject()
  const refresh = useRefreshKeys()
  const revoke = useMutation({
    mutationFn: () => api.post('/projects/{project_id}/api-keys/{key_id}/revoke', { path: { project_id: project.id, key_id: item.id } }),
    onSuccess: async () => { await refresh(); onClose() },
  })
  return (
    <Dialog title={`Revoke ${keyName(item)}, ending in ${item.last4}?`} onClose={onClose}>
      <p>Anything that signs in with this key stops working at once: people in this dashboard, scripts, CI checks and apps that send traces. A revoked key cannot be used again.</p>
      {revoke.isError && <ErrorNotice error={revoke.error} />}
      <div className="actions">
        <button type="button" className="danger" disabled={revoke.isPending} onClick={() => revoke.mutate()}>Revoke key</button>
        <button type="button" onClick={onClose}>Cancel</button>
      </div>
    </Dialog>
  )
}

function Settings() {
  const { project } = useProject()
  const keys = useGetPages(KEYS, { path: { project_id: project.id } })
  const [open, setOpen] = useState<'new' | 'archive' | Key | null>(null)
  const close = () => setOpen(null)
  return (
    <>
      <PageHeading title="Settings" />
      <Facts facts={[
        ['Environment', project.environment],
        ['Type', APP_TYPES[project.app_type as AppType] ?? project.app_type],
        ['Hidden trace fields', project.redact_fields.join(', ') || 'Only the usual secrets'],
        ['Created', when(project.created_at)],
      ]} />
      <Part title="API keys">
        <p>A key opens this project only. Use one for each person, script or app, so you can revoke it without stopping the others.</p>
        {keys.isPending && <Loading what="keys" />}
        {keys.isError && <ErrorNotice error={keys.error} onRetry={() => keys.refetch()} />}
        {keys.items?.length === 0 && <p>No keys yet.</p>}
        {keys.items && keys.items.length > 0 && (
          <TableBox label="API keys">
            <table>
              <thead><tr><th>Name</th><th>Key</th><th>May do</th><th>State</th><th>Created</th><th><span className="unseen">Actions</span></th></tr></thead>
              <tbody>
                {keys.items.map((k) => (
                  <tr key={k.id}>
                    <th scope="row">{keyName(k)}</th>
                    <td>{`ends in ${k.last4}`}</td>
                    <td>{k.scopes.map((s) => SCOPES[s][0]).join(', ')}</td>
                    <td><StatusLabel status={k.revoked_at ? 'revoked' : 'in_use'} />{k.revoked_at && <p className="quiet small">{when(k.revoked_at)}</p>}</td>
                    <td>{when(k.created_at)}</td>
                    <td>{!k.revoked_at && <button type="button" className="plain" aria-label={`Revoke ${keyName(k)}`} onClick={() => setOpen(k)}>Revoke</button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableBox>
        )}
        <ShowMore list={keys} />
        {!project.archived_at && <button type="button" onClick={() => setOpen('new')}>New key</button>}
      </Part>
      {!project.archived_at && (
        <Part title="Archive this project">
          <p>Its runs and reports stay readable, but nothing in it can be changed or run again.</p>
          <button type="button" className="danger" onClick={() => setOpen('archive')}>Archive project</button>
        </Part>
      )}
      {open === 'new' && <NewKey onClose={close} />}
      {open === 'archive' && <ArchiveProject project={project} onClose={close} />}
      {open && typeof open === 'object' && <RevokeKey item={open} onClose={close} />}
    </>
  )
}

export function SettingsPage() {
  const { admin } = useSignedIn()
  return admin ? <Settings /> : <Missing what="Page" />
}
