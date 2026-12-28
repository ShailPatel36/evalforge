import type { ReactNode } from 'react'

type Tone = 'good' | 'bad' | 'warn' | 'busy' | 'quiet'
/** Each tone has its own shape as well as its colour, so neither is needed to read a status. */
const SHAPES: Record<Tone, ReactNode> = {
  good: <path d="M2 6.5 5 9.5 10 3" fill="none" strokeWidth="2.2" />,
  bad: <path d="M2.5 2.5l7 7m0-7l-7 7" fill="none" strokeWidth="2.2" />,
  warn: <path d="M6 1 11.5 11H.5Z" strokeWidth="0" fill="currentColor" />,
  busy: <><circle cx="6" cy="6" r="4.6" fill="none" strokeWidth="1.6" /><path d="M6 1.4a4.6 4.6 0 0 1 0 9.2Z" fill="currentColor" strokeWidth="0" /></>,
  quiet: <path d="M2 6h8" fill="none" strokeWidth="2.2" />,
}
const STATUSES = {
  completed: ['good', 'Completed'],
  running: ['busy', 'Running'],
  queued: ['quiet', 'Queued'],
  run_failed: ['bad', 'Stopped early'],
  cancelled: ['quiet', 'Cancelled'],
  cancelling: ['busy', 'Cancelling'],
  pass: ['good', 'Passed'],
  fail: ['bad', 'Failed'],
  error: ['warn', 'Evaluation error'],
  not_applicable: ['quiet', 'Not applicable'],
  missing: ['warn', 'Not scored'],
  succeeded: ['good', 'Answered'],
  app_failed: ['warn', 'App failed'],
  skipped: ['quiet', 'Skipped'],
  pending: ['quiet', 'Waiting'],
  gate_pass: ['good', 'Gate passed'],
  gate_fail: ['bad', 'Gate blocked'],
} satisfies Record<string, [Tone, string]>
export type Status = keyof typeof STATUSES

export function StatusLabel({ status }: { status: Status }) {
  const [tone, text] = STATUSES[status]
  return (
    <span className={`status status-${tone}`}>
      <svg viewBox="0 0 12 12" aria-hidden="true" stroke="currentColor">{SHAPES[tone]}</svg>
      {text}
    </span>
  )
}

/** Stands beside every number the offline mock produced. */
export const SimulatedLabel = () => (
  <span className="simulated" title="Made by the offline mock. It shows that the pipeline works, not how good real answers are.">
    Simulated
  </span>
)
export const ReadOnlyLabel = () => <span className="tag">Read-only</span>
