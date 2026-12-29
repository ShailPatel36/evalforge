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
  improved: ['good', 'Improved'],
  regressed: ['bad', 'Regressed'],
  inconclusive: ['quiet', 'Inconclusive'],
  unavailable: ['warn', 'Unavailable'],
  trace_ok: ['good', 'Finished'],
  trace_error: ['bad', 'Had an error'],
  in_use: ['good', 'In use'],
  revoked: ['quiet', 'Revoked'],
  draft: ['quiet', 'Draft'],
  published: ['good', 'Published'],
  rated: ['good', 'Rated'],
  unrated: ['quiet', 'Not rated'],
  disagree: ['warn', 'Reviewers disagree'],
  proposed: ['quiet', 'Waiting for a decision'],
  approved: ['good', 'Approved'],
  rejected: ['bad', 'Rejected'],
  unknown_blocks: ['bad', 'Unknown, so it blocks'],
  gate_pass: ['good', 'Gate passed'],
  gate_fail: ['bad', 'Gate blocked'],
} satisfies Record<string, [Tone, string]>
export type Status = keyof typeof STATUSES
export const statusText = (status: Status) => STATUSES[status][1]

export function StatusLabel({ status, text = STATUSES[status][1] }: { status: Status; text?: string }) {
  const [tone] = STATUSES[status]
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

/** The API calls a stopped run "failed". Here "Failed" is only ever said of an answer. */
export const RUN_STATUSES: Record<string, Status> = {
  queued: 'queued', running: 'running', completed: 'completed', failed: 'run_failed', cancelled: 'cancelled',
}
export const RunStatus = ({ status, cancelling }: { status: string; cancelling?: boolean }) =>
  <StatusLabel status={cancelling && status === 'running' ? 'cancelling' : (RUN_STATUSES[status] ?? 'queued')} />

export const ReadOnlyLabel = () => <span className="tag">Read-only</span>
