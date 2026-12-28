import { useGet } from '../api/queries'
import { EmptyState, ErrorNotice, Loading, PageHeading } from '../components/ui'

export function RunsPage() {
  const runs = useGet('/runs')
  return (
    <>
      <PageHeading title="Runs" />
      {runs.isPending && <Loading what="runs" />}
      {runs.isError && <ErrorNotice error={runs.error} onRetry={() => runs.refetch()} />}
      {runs.data?.items.length === 0 && <EmptyState title="No runs yet" />}
    </>
  )
}
