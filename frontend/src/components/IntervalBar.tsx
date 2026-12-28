import { points, range } from '../lib/format'

const WIDTH = 200
const MIDDLE = WIDTH / 2
const EDGE = 8

/** A change and its 95% interval. The middle line is no change, and `reach` is the change that fills half the bar. */
export function IntervalBar({ low, delta, high, reach }: { low: number; delta: number; high: number; reach: number }) {
  const at = (x: number) => MIDDLE + (reach ? (x / reach) * (MIDDLE - EDGE) : 0)
  return (
    <svg className="interval" viewBox={`0 0 ${WIDTH} 20`} role="img" aria-label={`${points(delta)}, 95% interval ${range(low, high)}`}>
      <line className="interval-zero" x1={MIDDLE} x2={MIDDLE} y1="1" y2="19" />
      <line className="interval-range" x1={at(low)} x2={at(high)} y1="10" y2="10" />
      <circle cx={at(delta)} cy="10" r="4.5" />
    </svg>
  )
}
