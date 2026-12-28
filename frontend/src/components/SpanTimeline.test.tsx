import { render, screen, within } from '@testing-library/react'
import { span } from '../test/data'
import { SpanTimeline } from './SpanTimeline'

const rows = () => within(screen.getByRole('table')).getAllByRole('row').slice(1)
const bar = (row: HTMLElement) => {
  const rect = row.querySelector('rect')!
  return [Number(rect.getAttribute('x')), Number(rect.getAttribute('width'))] as const
}

test('nested, orphan and zero-length spans are all visible in order', () => {
  render(<SpanTimeline spans={[
    span('root', 0, 1000, { kind: 'agent', children: [
      span('search', 100, 200, { kind: 'retrieval', children: [span('cache hit', 150, 0)] }),
      span('write', 500, 500, { kind: 'llm', status: 'error' }),
    ] }),
    span('lost', 600, 100, { kind: 'tool', orphan: true }),
  ]} />)
  expect(rows().map((r) => within(r).getByRole('rowheader').firstElementChild!.textContent)).toEqual(['root', 'search', 'cache hit', 'write', 'lost'])
  expect(rows()[1]).toHaveTextContent('Search')
  expect(rows()[1]).toHaveTextContent('100 ms')
  expect(rows()[1]).toHaveTextContent('200 ms')
  expect(rows()[2]).toHaveTextContent('0 ms')
  expect(rows()[3]).toHaveTextContent('Had an error')
  expect(rows()[4]).toHaveTextContent('Parent step missing')
  expect(rows()[2]).toHaveTextContent('Inside search')
  expect(bar(rows()[1]!)).toEqual([100, 200])
  expect(bar(rows()[2]!)[1]).toBeGreaterThan(0)
})

test('every bar stays inside the drawing, even at the very end or when nothing took time', () => {
  const { unmount } = render(<SpanTimeline spans={[span('root', 0, 1000), span('end', 1000, 0)]} />)
  const [x, width] = bar(rows()[1]!)
  expect(x + width).toBeLessThanOrEqual(1000)
  unmount()
  render(<SpanTimeline spans={[span('instant', 0, 0)]} />)
  expect(bar(rows()[0]!).every(Number.isFinite)).toBe(true)
})

test('a step shows its details on request, as text', () => {
  render(<SpanTimeline spans={[span('root', 0, 10, { attributes: { 'tool.arguments': '<b>x</b>' } })]} />)
  expect(screen.getByText('Details')).toBeVisible()
  expect(screen.getByText(/<b>x<\/b>/)).toBeInTheDocument()
})

test('no steps says so', () => {
  render(<SpanTimeline spans={[]} />)
  expect(screen.getByText('This trace has no steps.')).toBeVisible()
})
