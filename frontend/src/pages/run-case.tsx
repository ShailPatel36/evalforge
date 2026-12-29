import { useEffect, useState, type ReactNode } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import type { Schema } from '../api/client'
import { useGet, useProject } from '../api/queries'
import { isActive, readFilters, runName, useRun, useRunCase, useRunCases, type Run } from '../api/runs'
import { SimulatedLabel, StatusLabel, type Status } from '../components/labels'
import { PlainText, PlainValue } from '../components/PlainText'
import { SpanTimeline } from '../components/SpanTimeline'
import { ErrorNotice, Facts, Loading, Missing, PageHeading, Part, TableBox, isMissing } from '../components/ui'
import { count, ms, score, tokens, usd } from '../lib/format'
import { CAUSES, errorKind, evaluatorName } from '../lib/names'
import { OverrideDialog, Overrides } from './override'

type Detail = Schema<'RunCaseDetail'>
type Result = Schema<'ResultOut'>
interface Found { doc_id: string; text: string; score?: number | null }
interface Call { name: string; arguments?: unknown; result?: unknown; error?: string | null }
const listIn = <T,>(response: Detail['response'], name: string) => (Array.isArray(response?.[name]) ? (response[name] as T[]) : [])
const docId = (index: number) => `found-${index + 1}`

/** Where this case stands in the filtered list, loading more of the list until the answer is known. */
function useNeighbours(runId: string, run: Run | undefined, caseId: string, search: URLSearchParams) {
  const list = useRunCases(runId, run, readFilters(search))
  const items = list.items ?? []
  const at = items.findIndex((c) => c.run_case_id === caseId)
  const { hasNextPage, isFetching, isError, fetchNextPage } = list
  const unsure = at === -1 || at === items.length - 1
  useEffect(() => {
    if (unsure && hasNextPage && !isFetching && !isError) void fetchNextPage()
  }, [unsure, hasNextPage, isFetching, isError, fetchNextPage])
  const outside = at === -1 && list.isSuccess && !hasNextPage
  return { at, matched: list.first?.matched ?? 0, here: items[at], previous: items[at - 1], next: at === -1 ? undefined : items[at + 1], outside }
}

function CaseNav({ run, place }: { run: Run | undefined; place: ReturnType<typeof useNeighbours> }) {
  const { runId = '' } = useParams()
  const { project } = useProject()
  const [search] = useSearchParams()
  const query = search.size ? `?${search}` : ''
  const base = `/p/${project.id}/runs/${runId}`
  const { at, matched, previous, next, outside } = place
  const name = run ? runName(run) : 'the run'
  return (
    <div className="case-nav">
      <Link to={base + query}>{`Back to ${name}`}</Link>
      <nav aria-label="Cases">
        {previous && <Link to={`${base}/cases/${previous.run_case_id}${query}`}>{`Previous: ${previous.case_id}`}</Link>}
        {at >= 0 && <span className="quiet">{`Case ${count(at + 1)} of ${count(matched)}${query && ' that match your filters'}`}</span>}
        {outside && <span className="quiet">This case does not match your filters</span>}
        {next && <Link to={`${base}/cases/${next.run_case_id}${query}`}>{`Next: ${next.case_id}`}</Link>}
      </nav>
    </div>
  )
}

const tidy = (text: string) => text.toLowerCase().replace(/\s+/g, ' ').trim()
/** The document a quote came from. One word alone proves nothing, so it never links. */
function source(quote: string, found: Found[]) {
  const wanted = tidy(quote)
  return wanted.includes(' ') ? found.findIndex((d) => tidy(d.text).includes(wanted)) : -1
}

const isText = (value: unknown): value is string => typeof value === 'string'
const isCall = (value: unknown): value is Call => typeof value === 'object' && value !== null && isText((value as Call).name)
const inWords = (value: unknown) =>
  isText(value) ? value : isCall(value) ? `${value.name} ${JSON.stringify(value.arguments ?? {})}` : JSON.stringify(value)

/** What the evaluator pointed at, without what the reason or the tool calls on this page already say. */
function Evidence({ result, found }: { result: Result; found: Found[] }) {
  const said = tidy(result.rationale)
  const isNew = (text: string) => !said.includes(tidy(text))
  const quotes = result.evidence.map((e) => e.quote).filter(isText)
    .map((quote) => ({ quote, at: source(quote, found) })).filter(({ quote, at }) => at >= 0 || isNew(quote))
  const others = result.evidence.flatMap((e) => Object.entries(e)).filter(([name]) => name !== 'quote' && name !== 'calls')
    .map(([name, value]) => [name, (Array.isArray(value) ? value : [value]).map(inWords).filter(isNew)] as const)
    .filter(([, words]) => words.length)
  if (!quotes.length && !others.length) return null
  return (
    <ul className="evidence">
      {quotes.map(({ quote, at }, i) => (
        <li key={i}><q dir="auto">{quote}</q>{at >= 0 && <> <a href={`#${docId(at)}`}>{`in ${found[at]!.doc_id}`}</a></>}</li>
      ))}
      {others.map(([name, words], i) => <li key={`${name}-${i}`}>{`${evaluatorName(name)}: `}<span dir="auto">{words.join(', ')}</span></li>)}
    </ul>
  )
}

function Scores({ detail, evaluators, found }: { detail: Detail; evaluators: string[]; found: Found[] }) {
  const { canWrite } = useProject()
  const [overriding, setOverriding] = useState<Result | null>(null)
  const scored = new Map(detail.results.map((r) => [r.name, r]))
  const names = [...new Set([...evaluators, ...scored.keys()])]
  return (
    <>
    <TableBox label="Scores">
      {/* On a phone each row stacks, so the reason stays in view. The roles keep it a table for screen readers. */}
      <table className="stack" role="table">
        <thead role="rowgroup">
          <tr role="row">
            <th role="columnheader">Evaluator</th><th role="columnheader">Result</th>
            <th role="columnheader" className="number">Score</th><th role="columnheader">Reason</th>
          </tr>
        </thead>
        <tbody role="rowgroup">
          {names.map((name) => {
            const r = scored.get(name)
            return (
              <tr key={name} role="row" id={`score-${name}`} tabIndex={-1}>
                <th scope="row" role="rowheader">{evaluatorName(name)}</th>
                <td role="cell"><StatusLabel status={(r?.status ?? 'missing') as Status} />{r?.simulated && <div><SimulatedLabel /></div>}</td>
                <td role="cell" className="number"><span className="phone">Score: </span>{r?.status === 'not_applicable' ? 'Not applicable' : score(r?.score)}</td>
                <td role="cell" className="reason">
                  {r ? <PlainText text={r.rationale} /> : <span className="quiet">There was no answer to score.</span>}
                  {r && <Evidence result={r} found={found} />}
                  {r && name.startsWith('judge_') && (
                    <p className="quiet small">{`Rubric version ${r.evaluator_version.slice(0, 8)}. Estimated judge cost ${usd(r.judge_cost_usd)}`}</p>
                  )}
                  {r && <Overrides items={r.overrides} />}
                  {r && canWrite && r.status !== 'not_applicable' && (
                    <button type="button" className="plain" aria-label={`Override ${evaluatorName(name)}`} onClick={() => setOverriding(r)}>Override</button>
                  )}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </TableBox>
    {overriding && <OverrideDialog result={overriding} onClose={() => setOverriding(null)} />}
    </>
  )
}

export const Documents = ({ docs, linked }: { docs: Found[]; linked?: boolean }) => (
  <ol className="items">
    {docs.map((d, i) => (
      <li key={i} id={linked ? docId(i) : undefined} tabIndex={linked ? -1 : undefined}>
        <h3>{d.doc_id}{typeof d.score === 'number' && <span className="quiet">{` Search score ${score(d.score)}`}</span>}</h3>
        <PlainText text={d.text} />
      </li>
    ))}
  </ol>
)

export const Calls = ({ calls, made }: { calls: Call[]; made?: boolean }) => (
  <ol className="items">
    {calls.map((c, i) => (
      <li key={i}>
        <h3>{c.name}</h3>
        <PlainValue value={c.arguments ?? {}} />
        {made && (c.error ? (
          <><p><StatusLabel status="trace_error" /></p><PlainText text={c.error} /></>
        ) : (
          <><p className="quiet">Returned</p><PlainValue value={c.result ?? null} /></>
        ))}
      </li>
    ))}
  </ol>
)

function Answer({ detail }: { detail: Detail }) {
  if (detail.status === 'pending' || detail.status === 'running') return <p>The app has not answered yet.</p>
  if (detail.status === 'skipped') return <p>The run ended before this case was asked.</p>
  if (detail.output === null) return <p>The app returned no answer.</p>
  return detail.output.trim() ? <PlainText text={detail.output} /> : <p>The app returned an empty answer.</p>
}

function Timeline({ traceId }: { traceId: string | null }) {
  const { project } = useProject()
  const trace = useGet('/traces/{trace_id}', { path: { trace_id: traceId ?? '' } }, { enabled: traceId !== null })
  if (traceId === null) return <p>No trace was recorded for this case.</p>
  if (trace.error) return <ErrorNotice error={trace.error} onRetry={() => trace.refetch()} />
  if (!trace.data) return <Loading what="the timeline" />
  return <><SpanTimeline spans={trace.data.spans} /><p><Link to={`/p/${project.id}/traces/${traceId}`}>Open the full trace</Link></p></>
}

function Causes({ causes }: { causes: Detail['causes'] }) {
  if (!causes.length) return null
  const place = ({ kind, evaluator }: Detail['causes'][number]) =>
    kind === 'retrieval_miss' ? ['documents', 'See the documents'] : kind === 'wrong_tool_use' ? ['tool-calls', 'See the tool calls']
      : evaluator ? [`score-${evaluator}`, 'See the score'] : null
  return (
    <Part title="Why it failed">
      <ul className="items">
        {causes.map((c) => {
          const to = place(c)
          return (
            <li key={c.kind}>
              <h3>{CAUSES[c.kind]}</h3>
              <PlainText text={c.reason} />
              {to && <a href={`#${to[0]}`}>{to[1]}</a>}
            </li>
          )
        })}
      </ul>
    </Part>
  )
}

function Pair({ children }: { children: ReactNode }) {
  return <div className="pair">{children}</div>
}

function CaseBody({ detail, run }: { detail: Detail; run: Run | undefined }) {
  const given = detail.case
  const found = listIn<Found>(detail.response, 'retrieved')
  const calls = listIn<Call>(detail.response, 'tool_calls')
  const unfinished = detail.status === 'pending' || detail.status === 'running'
  return (
    <>
      {detail.status === 'app_failed' && detail.error_message && <div className="notice"><PlainText text={detail.error_message} /></div>}
      <Part title="Question"><PlainText text={given.input} /></Part>
      <Pair>
        <Part title="Expected answer">
          {given.expected_output == null ? <p>This case has no expected answer.</p> : <PlainText text={given.expected_output} />}
        </Part>
        <Part title="The app's answer"><Answer detail={detail} /></Part>
      </Pair>
      <Causes causes={detail.causes} />
      <Part title="Scores">
        {unfinished || detail.status === 'skipped' ? <p>This case has not been scored.</p> : (
          <Scores detail={detail} evaluators={Object.keys(run?.summary.evaluators ?? {})} found={found} />
        )}
      </Part>
      <Pair>
        <Part title="Documents that hold the answer">
          {given.reference_context?.length ? <Documents docs={given.reference_context} /> : <p>This case names no documents.</p>}
        </Part>
        <Part title="Documents the app found" anchor="documents">
          {found.length ? <Documents docs={found} linked /> : <p>{detail.status === 'succeeded' ? 'The app found no documents.' : 'None were reported.'}</p>}
        </Part>
      </Pair>
      <Pair>
        <Part title="Expected tool calls">
          {given.expected_tool_calls?.length ? <Calls calls={given.expected_tool_calls} /> : (
            <p>{given.expected_tool_calls ? 'This case expects no tool calls.' : 'This case does not say which tools to call.'}</p>
          )}
        </Part>
        <Part title="Tool calls the app made" anchor="tool-calls">
          {calls.length ? <Calls calls={calls} made /> : <p>{detail.status === 'succeeded' ? 'The app called no tools.' : 'None were reported.'}</p>}
        </Part>
      </Pair>
      <Part title="Timeline">
        <Facts facts={[
          ['Latency', ms(detail.latency_ms)],
          ['Tokens in / out', tokens(detail)],
          ['Estimated app cost', usd(detail.app_cost_usd)],
        ]} />
        <Timeline traceId={detail.trace_id} />
      </Part>
    </>
  )
}

export function RunCasePage() {
  const { runId = '', runCaseId = '' } = useParams()
  const [search] = useSearchParams()
  const run = useRun(runId)
  const loaded = useRunCase(runCaseId)
  const { project, canWrite } = useProject()
  const place = useNeighbours(runId, run.data, runCaseId, search)
  const detail = loaded.data
  if (isMissing(loaded.error) || (detail && detail.run_id !== runId)) return <Missing what="Case" />
  const name = detail?.case.case_id ?? place.here?.case_id
  return (
    <>
      <CaseNav run={run.data} place={place} />
      {name && (
        <PageHeading title={`Case ${name}`}>
          {detail && <StatusLabel status={detail.status as Status} text={detail.error_kind ? `App failed (${errorKind(detail.error_kind)})` : undefined} />}
          {detail?.simulated && <SimulatedLabel />}
          {detail && <span className="tags">{[...(detail.case.tags ?? []), `${detail.case.difficulty} difficulty`].map((t) => <span key={t} className="tag">{t}</span>)}</span>}
          {canWrite && detail?.trace_id && detail.causes.length > 0 && <Link className="button" to={`/p/${project.id}/traces/${detail.trace_id}/propose`}>Make this a test case</Link>}
        </PageHeading>
      )}
      {run.error && !isActive(run.data) && <ErrorNotice error={run.error} onRetry={() => run.refetch()} />}
      {loaded.error && <ErrorNotice error={loaded.error} onRetry={() => loaded.refetch()} />}
      {detail ? <CaseBody key={runCaseId} detail={detail} run={run.data} /> : !loaded.error && <Loading what="the case" />}
    </>
  )
}
