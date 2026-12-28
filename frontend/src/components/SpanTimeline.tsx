import type { Schema } from '../api/client'
import { ms } from '../lib/format'
import { StatusLabel } from './labels'
import { PlainValue } from './PlainText'
import { TableBox } from './ui'

type Span = Schema<'SpanOut'>
const KINDS: Record<string, string> = { llm: 'Model call', retrieval: 'Search', tool: 'Tool call', agent: 'Agent', other: 'Other' }
const WIDTH = 1000
const THINNEST = 6
const DEEPEST_INDENT = 8

interface Row { span: Span; depth: number; parent?: Span }
/** Parents before children, each in the order the API sent. A loop, not recursion: traces can nest very deep. */
function flatten(spans: Span[]) {
  const rows: Row[] = []
  const waiting: Row[] = spans.map((span) => ({ span, depth: 0 })).reverse()
  for (let row = waiting.pop(); row; row = waiting.pop()) {
    rows.push(row)
    const { span, depth } = row
    waiting.push(...span.children.map((child) => ({ span: child, depth: depth + 1, parent: span })).reverse())
  }
  return rows
}

/** Each row is one step: its bar shows when it ran, and the cells beside it say the same in text. */
export function SpanTimeline({ spans }: { spans: Span[] }) {
  const rows = flatten(spans)
  if (!rows.length) return <p>This trace has no steps.</p>
  const starts = rows.map(({ span }) => Date.parse(span.started_at))
  const first = starts.reduce((a, b) => Math.min(a, b))
  const last = rows.reduce((end, { span }, i) => Math.max(end, starts[i]! + span.duration_ms), first)
  const scale = WIDTH / (last - first || 1)
  return (
    <TableBox label="Timeline">
      <table>
        <thead>
          <tr>
            <th>Step</th><th><span className="unseen">When it ran</span></th><th className="number">Started after</th>
            <th className="number">Took</th><th>Kind</th><th>Status</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ span, depth, parent }, i) => {
            const after = starts[i]! - first
            const width = Math.min(WIDTH, Math.max(THINNEST, span.duration_ms * scale))
            return (
              <tr key={span.span_id}>
                <th scope="row" style={{ paddingInlineStart: `${0.9 + Math.min(depth, DEEPEST_INDENT) * 1.1}rem` }}>
                  <span dir="auto">{span.name}</span>
                  {parent && <span className="unseen">{` Inside ${parent.name}`}</span>}
                  {span.orphan && <> <span className="tag">Parent step missing</span></>}
                  {Object.keys(span.attributes).length > 0 && (
                    <details><summary>Details</summary><PlainValue value={span.attributes} /></details>
                  )}
                </th>
                <td className="span-cell">
                  <svg className={`span span-${span.status}`} viewBox={`0 0 ${WIDTH} 10`} preserveAspectRatio="none" aria-hidden="true">
                    <rect x={Math.min(after * scale, WIDTH - width)} width={width} height="10" />
                  </svg>
                </td>
                <td className="number">{ms(after)}</td>
                <td className="number">{ms(span.duration_ms)}</td>
                <td>{KINDS[span.kind] ?? span.kind}</td>
                <td><StatusLabel status={span.status === 'error' ? 'trace_error' : 'trace_ok'} /></td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </TableBox>
  )
}
