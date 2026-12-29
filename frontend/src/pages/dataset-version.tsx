import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router'
import { splitName, useRefreshDatasets, useVersion, type Version } from '../api/datasets'
import type { Schema } from '../api/client'
import { useApi, useGetPages, useProject } from '../api/queries'
import { StatusLabel } from '../components/labels'
import { PlainText, PlainValue } from '../components/PlainText'
import { Dialog, EmptyState, ErrorNotice, Facts, Loading, Missing, PageHeading, Part, Saved, ShowMore, TableBox, isMissing } from '../components/ui'
import { count } from '../lib/format'

function Publish({ version, onClose }: { version: Version; onClose: () => void }) {
  const api = useApi()
  const refresh = useRefreshDatasets()
  const publish = useMutation({
    mutationFn: () => api.post('/dataset-versions/{version_id}/publish', { path: { version_id: version.id } }),
    onSuccess: async () => { await refresh(); onClose() },
  })
  return (
    <Dialog title={`Publish ${version.dataset_name} v${version.number}?`} onClose={onClose}>
      <p>Runs can use it once it is published, and it can no longer change. To edit the cases later, clone it to a new version.</p>
      {publish.isError && <ErrorNotice error={publish.error} />}
      <div className="actions">
        <button type="button" className="primary" disabled={publish.isPending} onClick={() => publish.mutate()}>Publish version</button>
        <button type="button" onClick={onClose}>Cancel</button>
      </div>
    </Dialog>
  )
}

function CaseDetails({ item, traceId }: { item: Schema<'CaseIn'>; traceId?: string }) {
  const { project } = useProject()
  const facts: [string, unknown][] = [
    ['Reference documents', item.reference_context?.length ? item.reference_context : undefined],
    ['Expected tool calls', item.expected_tool_calls ?? undefined],
    ['Metadata', Object.keys(item.metadata ?? {}).length ? item.metadata : undefined],
  ]
  return (
    <>
    <details>
      <summary className="case-input">{item.input.length > 160 ? `${item.input.slice(0, 160)}...` : item.input}</summary>
      {item.input.length > 160 && <><h3>Question</h3><PlainText text={item.input} /></>}
      <h3>Expected answer</h3>
      {item.expected_output == null ? <p className="quiet">None given</p> : <PlainText text={item.expected_output} />}
      {facts.filter(([, value]) => value !== undefined).map(([name, value]) => <div key={name}><h3>{name}</h3><PlainValue value={value} /></div>)}
    </details>
    {traceId && <p className="small"><Link to={`/p/${project.id}/traces/${traceId}`}>Made from a trace</Link></p>}
    </>
  )
}

function Cases({ version, addTo }: { version: Version; addTo: string | false }) {
  const [search] = useSearchParams()
  const tag = search.get('tag') ?? ''
  const cases = useGetPages('/dataset-versions/{version_id}/cases', { path: { version_id: version.id }, query: { tag: tag || undefined } })
  const lineage: Record<string, string> = Object.assign({}, ...(cases.data?.pages ?? []).map((p) => p.lineage))
  return (
    <Part title="Cases">
      {tag && <p>{`Only cases tagged ${tag}. `}<Link to="?" preventScrollReset>Show all cases</Link></p>}
      {cases.isPending && <Loading what="cases" />}
      {cases.isError && <ErrorNotice error={cases.error} onRetry={() => cases.refetch()} />}
      {cases.items?.length === 0 && (tag ? <p>No case has this tag.</p> : (
        <EmptyState title="No cases yet">{addTo ? <p>Add a case here, or import a file as a new version.</p> : <p>This version is empty.</p>}</EmptyState>
      ))}
      {cases.items && cases.items.length > 0 && (
        <>
          <p className="quiet">{`Showing ${count(cases.items.length)} of ${count(cases.first?.total)}`}</p>
          <TableBox label="Cases">
            <table>
              <thead><tr><th>Case</th><th>Question</th><th>Tags</th><th>Difficulty</th></tr></thead>
              <tbody>
                {cases.items.map((c) => (
                  <tr key={c.case_id}>
                    <th scope="row">{c.case_id}</th>
                    <td className="reason"><CaseDetails item={c} traceId={lineage[c.case_id]} /></td>
                    <td><span className="tags">{c.tags?.map((t) => <Link key={t} className="tag" to={`?tag=${encodeURIComponent(t)}`} preventScrollReset>{t}</Link>)}</span></td>
                    <td>{c.difficulty}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableBox>
        </>
      )}
      <ShowMore list={cases} />
    </Part>
  )
}

export function DatasetVersionPage() {
  const { versionId = '' } = useParams()
  const { project, canWrite } = useProject()
  const api = useApi()
  const navigate = useNavigate()
  const refresh = useRefreshDatasets()
  const saved = (useLocation().state as { saved?: string } | null)?.saved
  const [publishing, setPublishing] = useState(false)
  const loaded = useVersion(versionId)
  const clone = useMutation({
    mutationFn: () => api.post('/dataset-versions/{version_id}/clone', { path: { version_id: versionId } }),
    onSuccess: (draft) => {
      void refresh()
      void navigate(`/p/${project.id}/datasets/versions/${draft.id}`, { state: { saved: `Version ${draft.number} is a draft copy. Change it, then publish it.` } })
    },
  })
  const version = loaded.data
  if (!version) {
    if (isMissing(loaded.error)) return <Missing what="Dataset version" />
    return loaded.error ? <ErrorNotice error={loaded.error} onRetry={() => loaded.refetch()} /> : <Loading what="the dataset" />
  }
  const published = version.status === 'published'
  const add = `/p/${project.id}/datasets/versions/${version.id}/cases/new`
  return (
    <>
      <PageHeading title={`${version.dataset_name} v${version.number}`}>
        <StatusLabel status={published ? 'published' : 'draft'} />
        {canWrite && (
          <div className="actions">
            {!published && version.case_count > 0 && <button type="button" className="primary" onClick={() => setPublishing(true)}>Publish</button>}
            {!published && <Link className="button" to={add}>Add case</Link>}
            {published && <Link className="button primary" to={`/p/${project.id}/runs/new?dataset=${version.id}`}>Start a run</Link>}
            {published && <button type="button" disabled={clone.isPending} onClick={() => clone.mutate()}>Clone to a new draft</button>}
          </div>
        )}
      </PageHeading>
      <Saved message={saved} />
      {clone.isError && <ErrorNotice error={clone.error} />}
      <Facts facts={[['Cases', count(version.case_count)], ['Split', splitName(version.split)], ['Fingerprint', version.content_hash.slice(0, 8)]]} />
      <p className="quiet">{published ? 'Published versions never change, so results stay comparable.' : 'Runs can use this version once it is published.'}</p>
      <Cases key={version.id} version={version} addTo={canWrite && !published && add} />
      {publishing && <Publish version={version} onClose={() => setPublishing(false)} />}
    </>
  )
}
