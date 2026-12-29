import { useMutation } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { splitName, useRefreshDatasets } from '../api/datasets'
import { useApi, useGetPages, useProject } from '../api/queries'
import { StatusLabel } from '../components/labels'
import { Dialog, EmptyState, ErrorNotice, Field, Loading, PageHeading, Part, ShowMore, TableBox, fieldError } from '../components/ui'
import { count } from '../lib/format'

function NewDataset({ onClose }: { onClose: () => void }) {
  const api = useApi()
  const { project } = useProject()
  const refresh = useRefreshDatasets()
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const create = useMutation({
    mutationFn: () => api.post('/datasets', { body: { name: name.trim() } }),
    onSuccess: (dataset) => {
      void refresh()
      void navigate(`/p/${project.id}/datasets/${dataset.id}/import`)
    },
  })
  const submit = (event: FormEvent) => {
    event.preventDefault()
    create.mutate()
  }
  return (
    <Dialog title="New dataset" onClose={onClose}>
      <form onSubmit={submit}>
        <Field label="Name" hint="For example support questions." error={fieldError(create.error, 'name')}>
          {(p) => <input {...p} required pattern=".*\S.*" maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />}
        </Field>
        {create.isError && <ErrorNotice error={create.error} />}
        <div className="actions">
          <button type="submit" className="primary" disabled={create.isPending}>Create dataset</button>
          <button type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  )
}

export function DatasetsPage() {
  const { project, canWrite } = useProject()
  const [creating, setCreating] = useState(false)
  const datasets = useGetPages('/datasets', {})
  const base = `/p/${project.id}/datasets`
  return (
    <>
      <PageHeading title="Datasets">
        <Link to={`${base}/proposals`}>Proposed cases</Link>
        {canWrite && <button type="button" className="primary" onClick={() => setCreating(true)}>New dataset</button>}
      </PageHeading>
      {datasets.isPending && <Loading what="datasets" />}
      {datasets.isError && <ErrorNotice error={datasets.error} onRetry={() => datasets.refetch()} />}
      {datasets.items?.length === 0 && (
        <EmptyState title="No datasets yet"><p>A dataset holds the questions your app is tested with and the answers you expect. Import them from a JSONL or CSV file.</p></EmptyState>
      )}
      {datasets.items?.map((d) => (
        <Part key={d.id} title={d.name}>
          {d.versions?.length ? (
            <TableBox label={`Versions of ${d.name}`}>
              <table>
                <thead><tr><th>Version</th><th>State</th><th>Split</th><th className="number">Cases</th></tr></thead>
                <tbody>
                  {[...d.versions].reverse().map((v) => (
                    <tr key={v.id}>
                      <th scope="row"><Link to={`${base}/versions/${v.id}`}>{`${d.name} v${v.number}`}</Link></th>
                      <td><StatusLabel status={v.status === 'published' ? 'published' : 'draft'} /></td>
                      <td>{splitName(v.split)}</td>
                      <td className="number">{count(v.case_count)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableBox>
          ) : <p>No cases imported yet.</p>}
          {canWrite && <Link className="button" to={`${base}/${d.id}/import`} aria-label={`Import a new version of ${d.name}`}>Import a new version</Link>}
        </Part>
      ))}
      <ShowMore list={datasets} />
      {creating && <NewDataset onClose={() => setCreating(false)} />}
    </>
  )
}
