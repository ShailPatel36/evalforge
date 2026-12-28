import { Link, useLocation } from 'react-router'
import { useGetPages, useProject } from '../api/queries'
import { PlainText } from '../components/PlainText'
import { EmptyState, ErrorNotice, Loading, PageHeading, Saved, ShowMore, TableBox } from '../components/ui'
import { when } from '../lib/format'
import { configFacts, type Config } from '../lib/config'

export function ConfigsPage() {
  const { project, canWrite } = useProject()
  const configs = useGetPages('/configs', {})
  const saved = (useLocation().state as { saved?: string } | null)?.saved
  const base = `/p/${project.id}`
  return (
    <>
      <PageHeading title="Configurations">
        {canWrite && <Link className="button primary" to={`${base}/configs/new`}>New configuration</Link>}
      </PageHeading>
      <Saved message={saved} />
      {configs.isPending && <Loading what="configurations" />}
      {configs.isError && <ErrorNotice error={configs.error} onRetry={() => configs.refetch()} />}
      {configs.items?.length === 0 && (
        <EmptyState title="No configurations yet"><p>A configuration says which version of your app to test and how to score its answers.</p></EmptyState>
      )}
      {configs.items && configs.items.length > 0 && (
        <TableBox label="Configurations">
          <table>
            <thead><tr><th>Configuration</th><th>What it tests</th><th>Created</th>{canWrite && <th><span className="unseen">Actions</span></th>}</tr></thead>
            <tbody>
              {configs.items.map((c) => (
                <tr key={c.id}>
                  <th scope="row">{`${c.name} v${c.version}`}</th>
                  <td className="reason">
                    <details>
                      <summary>Details</summary>
                      <dl className="lines">
                        {configFacts(c.body as unknown as Config).filter(([, value]) => value).map(([name, value]) => (
                          <div key={name}><dt className="quiet small">{name}</dt><dd><PlainText text={value} /></dd></div>
                        ))}
                      </dl>
                    </details>
                  </td>
                  <td>{when(c.created_at)}</td>
                  {canWrite && (
                    <td>
                      <div className="actions">
                        <Link to={`${base}/runs/new?config=${c.id}`} aria-label={`Start a run with ${c.name} v${c.version}`}>Start a run</Link>
                        <Link to={`${base}/configs/new?from=${c.id}`} aria-label={`New version of ${c.name}`}>New version</Link>
                      </div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      )}
      <ShowMore list={configs} />
    </>
  )
}
