import { Link, useParams } from 'react-router'
import { useGet, useProject } from '../api/queries'
import { SimulatedLabel, StatusLabel } from '../components/labels'
import { PlainValue } from '../components/PlainText'
import { SpanTimeline } from '../components/SpanTimeline'
import { ErrorNotice, Facts, Loading, Missing, PageHeading, Part, isMissing } from '../components/ui'
import { MISSING, ms, tokens, when } from '../lib/format'
import { traceStatus } from './traces'

const Recorded = ({ value }: { value: unknown }) => (value == null ? <p>Nothing was recorded.</p> : <PlainValue value={value} />)

export function TracePage() {
  const { traceId = '' } = useParams()
  const { project, canWrite } = useProject()
  const loaded = useGet('/traces/{trace_id}', { path: { trace_id: traceId } })
  const trace = loaded.data
  if (!trace) {
    if (isMissing(loaded.error)) return <Missing what="Trace" />
    return loaded.error ? <ErrorNotice error={loaded.error} onRetry={() => loaded.refetch()} /> : <Loading what="the trace" />
  }
  return (
    <>
      <PageHeading title={trace.name}>
        <StatusLabel status={traceStatus(trace)} />
        {trace.simulated && <SimulatedLabel />}
        {canWrite && <Link className="button" to={`/p/${project.id}/traces/${trace.id}/propose`}>Make this a test case</Link>}
      </PageHeading>
      <p className="quiet wrap">{`Trace ID ${trace.trace_id}`}</p>
      <Facts facts={[
        ['Started', when(trace.started_at)],
        ['Took', ms(trace.duration_ms)],
        ['Model', trace.model ?? MISSING],
        ['Tokens in / out', tokens(trace.usage)],
      ]} />
      <Part title="Timeline"><SpanTimeline spans={trace.spans} /></Part>
      <Part title="Input"><Recorded value={trace.input} /></Part>
      <Part title="Output"><Recorded value={trace.output} /></Part>
    </>
  )
}
