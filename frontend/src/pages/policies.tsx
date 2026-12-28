import { Link, useLocation } from 'react-router'
import { useGetPages, useProject } from '../api/queries'
import { EmptyState, ErrorNotice, Loading, PageHeading, Saved, ShowMore, TableBox } from '../components/ui'
import { when } from '../lib/format'
import { policyRules, type Policy } from '../lib/gate'

export function PoliciesPage() {
  const { project, canWrite } = useProject()
  const policies = useGetPages('/gate-policies', {})
  const saved = (useLocation().state as { saved?: string } | null)?.saved
  const create = `/p/${project.id}/policies/new`
  return (
    <>
      <PageHeading title="Release policies">
        {canWrite && <Link className="button primary" to={create}>New policy</Link>}
      </PageHeading>
      <Saved message={saved} />
      {policies.isPending && <Loading what="policies" />}
      {policies.isError && <ErrorNotice error={policies.error} onRetry={() => policies.refetch()} />}
      {policies.items?.length === 0 && (
        <EmptyState title="No release policies yet">
          <p>A release policy sets the limits a run must meet, such as the lowest pass rate. A run that misses one limit is blocked, and so is a run that cannot be measured.</p>
        </EmptyState>
      )}
      {policies.items && policies.items.length > 0 && (
        <TableBox label="Release policies">
          <table>
            <thead><tr><th>Policy</th><th>Rules</th><th>Created</th>{canWrite && <th><span className="unseen">Actions</span></th>}</tr></thead>
            <tbody>
              {policies.items.map((p) => {
                const rules = policyRules(p.body as Policy)
                return (
                  <tr key={p.id}>
                    <th scope="row">{`${p.name} v${p.version}`}</th>
                    <td className="roomy"><details><summary>Rules</summary><ul>{rules.map((r) => <li key={r}>{r}</li>)}</ul></details></td>
                    <td>{when(p.created_at)}</td>
                    {canWrite && <td><Link to={`${create}?from=${p.id}`} aria-label={`New version of ${p.name}`}>New version</Link></td>}
                  </tr>
                )
              })}
            </tbody>
          </table>
        </TableBox>
      )}
      <ShowMore list={policies} />
    </>
  )
}
