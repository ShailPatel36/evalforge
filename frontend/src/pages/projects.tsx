import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import type { Schema } from '../api/client'
import { useApi, useGet } from '../api/queries'
import { ReadOnlyLabel } from '../components/labels'
import { Dialog, EmptyState, ErrorNotice, Field, Loading, PageHeading, TableBox, fieldError } from '../components/ui'
import { when } from '../lib/format'

export const APP_TYPES = { llm: 'Single prompt (LLM)', rag: 'Answers from documents (RAG)', agent: 'Uses tools (agent)' }
export type AppType = keyof typeof APP_TYPES

function useRefreshProjects() {
  const client = useQueryClient()
  return () => client.invalidateQueries({ predicate: ({ queryKey }) => ['/projects', '/projects/{project_id}'].includes(String(queryKey[1])) })
}

function NewProject({ onClose }: { onClose: () => void }) {
  const api = useApi()
  const refresh = useRefreshProjects()
  const [form, setForm] = useState({ name: '', environment: '', app_type: 'llm' as AppType })
  const create = useMutation({
    mutationFn: () => api.post('/projects', { body: form as Schema<'ProjectIn'> }),
    onSuccess: () => { refresh(); onClose() },
  })
  const submit = (event: FormEvent) => {
    event.preventDefault()
    create.mutate()
  }
  return (
    <Dialog title="New project" onClose={onClose}>
      <form onSubmit={submit}>
        <Field label="Name" error={fieldError(create.error, 'name')}>
          {(p) => <input {...p} required maxLength={200} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />}
        </Field>
        <Field label="Environment" hint="For example dev, staging or demo." error={fieldError(create.error, 'environment')}>
          {(p) => <input {...p} required value={form.environment} onChange={(e) => setForm({ ...form, environment: e.target.value })} />}
        </Field>
        <Field label="Application type" error={fieldError(create.error, 'app_type')}>
          {(p) => (
            <select {...p} value={form.app_type} onChange={(e) => setForm({ ...form, app_type: e.target.value as AppType })}>
              {Object.entries(APP_TYPES).map(([value, name]) => <option key={value} value={value}>{name}</option>)}
            </select>
          )}
        </Field>
        {create.isError && <ErrorNotice error={create.error} />}
        <div className="actions">
          <button type="submit" className="primary" disabled={create.isPending}>Create project</button>
          <button type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  )
}

export function ArchiveProject({ project, onClose }: { project: Schema<'ProjectOut'>; onClose: () => void }) {
  const api = useApi()
  const refresh = useRefreshProjects()
  const [typed, setTyped] = useState('')
  const archive = useMutation({
    mutationFn: () => api.post('/projects/{project_id}/archive', { path: { project_id: project.id } }),
    onSuccess: () => { refresh(); onClose() },
  })
  const submit = (event: FormEvent) => {
    event.preventDefault()
    archive.mutate()
  }
  return (
    <Dialog title={`Archive ${project.name}?`} onClose={onClose}>
      <form onSubmit={submit}>
        <p>Its runs and reports stay readable, but nothing in it can be changed or run again. This cannot be undone.</p>
        <Field label={`Type ${project.name} to confirm`}>
          {(p) => <input {...p} autoComplete="off" value={typed} onChange={(e) => setTyped(e.target.value)} />}
        </Field>
        {archive.isError && <ErrorNotice error={archive.error} />}
        <div className="actions">
          <button type="submit" className="danger" disabled={typed !== project.name || archive.isPending}>Archive project</button>
          <button type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  )
}

export function ProjectsPage() {
  const [archived, setArchived] = useState(false)
  const [creating, setCreating] = useState(false)
  const [archiving, setArchiving] = useState<Schema<'ProjectOut'> | null>(null)
  const projects = useGet('/projects', { query: { include_archived: archived, limit: 200 } })
  const rows = projects.data?.items
  return (
    <>
      <PageHeading title="Projects">
        <button type="button" className="primary" onClick={() => setCreating(true)}>New project</button>
      </PageHeading>
      <label className="check">
        <input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> Show archived projects
      </label>
      {projects.isError && <ErrorNotice error={projects.error} onRetry={() => projects.refetch()} />}
      {projects.isPending && <Loading what="projects" />}
      {rows?.length === 0 && (
        <EmptyState title="No projects yet"><p>A project keeps one app's test cases, runs and release rules together.</p></EmptyState>
      )}
      {rows && rows.length > 0 && (
        <TableBox label="Projects">
          <table>
            <thead><tr><th>Name</th><th>Environment</th><th>Type</th><th>Created</th><th><span className="unseen">Actions</span></th></tr></thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.id}>
                  <th scope="row"><Link to={`/p/${p.id}/runs`}>{p.name}</Link> {p.archived_at && <ReadOnlyLabel />}</th>
                  <td>{p.environment}</td>
                  <td>{APP_TYPES[p.app_type as AppType] ?? p.app_type}</td>
                  <td>{when(p.created_at)}</td>
                  <td>{!p.archived_at && <button type="button" className="plain" aria-label={`Archive ${p.name}`} onClick={() => setArchiving(p)}>Archive</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      )}
      {projects.data?.next_cursor && <p className="quiet">Only the first 200 projects are shown.</p>}
      {creating && <NewProject onClose={() => setCreating(false)} />}
      {archiving && <ArchiveProject project={archiving} onClose={() => setArchiving(null)} />}
    </>
  )
}
