import type { Schema } from '../api/client'

export const PROJECT: Schema<'ProjectOut'> = {
  id: 'p1',
  name: 'Support demo',
  environment: 'demo',
  app_type: 'rag',
  redact_fields: [],
  archived_at: null,
  created_at: '2026-12-01T10:00:00Z',
}
export const KEY_SESSION: Schema<'SessionOut'> = { admin: false, scopes: ['read', 'write'], project: PROJECT }
export const ADMIN_SESSION: Schema<'SessionOut'> = {
  admin: true,
  scopes: ['ingest', 'read', 'write'],
  project: null,
}
export const page = <T,>(...items: T[]) => ({ items, next_cursor: null })

export const metric = (passed: number, failed: number, more: Partial<Schema<'EvaluatorMetric'>> = {}) => {
  const m = { errors: 0, missing: 0, not_applicable: 0, ...more }
  const scored = passed + failed
  const applicable = scored + m.errors + m.missing
  return {
    ...m,
    passed,
    failed,
    pass_rate: scored ? passed / scored : null,
    coverage: applicable ? scored / applicable : null,
    error_rate: applicable ? m.errors / applicable : null,
  } satisfies Schema<'EvaluatorMetric'>
}

type Run = Schema<'RunDetail'>
export function run(changes: Partial<Run> = {}, summary: Partial<Run['summary']> = {}): Run {
  return {
    id: 'r1',
    dataset_version_id: 'v1',
    config_id: 'c1',
    status: 'completed',
    stop_reason: null,
    error: null,
    cancel_requested: false,
    limits: {},
    created_at: '2026-12-01T10:00:00Z',
    started_at: '2026-12-01T10:00:01Z',
    finished_at: '2026-12-01T10:01:00Z',
    progress: { total: 100, pending: 0, running: 0, succeeded: 100, app_failed: 0, skipped: 0 },
    provenance: {
      dataset: { name: 'support', version: 1, split: 'holdout', content_hash: 'h' },
      config: { name: 'support-assistant', version: 2, content_hash: 'h', model: 'mock', prompt_version: 'v2' },
    },
    ...changes,
    summary: {
      run_status: changes.status ?? 'completed',
      dataset_cases: 100,
      cases_total: 100,
      succeeded: 100,
      app_failed: 0,
      skipped: 0,
      evaluators: { judge_correctness: metric(48, 52), tool_arguments: metric(22, 5, { not_applicable: 73 }) },
      p50_ms: 567,
      p95_ms: 713.95,
      input_tokens: 20947,
      output_tokens: 2528,
      app_cost_usd: '0.0126041',
      avg_app_cost_usd: '0.000126041',
      judge_cost_usd: '0.0374051',
      by_tag: { critical: { cases_total: 9, evaluators: { judge_correctness: metric(0, 9), tool_arguments: metric(0, 0, { not_applicable: 9 }) } } },
      simulated: true,
      ...summary,
    },
  }
}

export const runCase = (id: string, results: Record<string, string>, more: Partial<Schema<'RunCaseRow'>> = {}) => ({
  run_case_id: `rc-${id}`,
  case_id: id,
  status: 'succeeded',
  tags: [],
  latency_ms: 567,
  error_kind: null,
  trace_id: 't1',
  simulated: true,
  results,
  ...more,
} satisfies Schema<'RunCaseRow'>)

export const cases = (items: Schema<'RunCaseRow'>[], matched = items.length, total = 100, next: string | null = null) =>
  ({ items, matched, total, next_cursor: next } satisfies Schema<'RunCasePage'>)

export const result = (name: string, status: string, more: Partial<Schema<'ResultOut'>> = {}) => ({
  name,
  status,
  score: status === 'pass' ? 1 : status === 'fail' ? 0 : null,
  rationale: `Reason for ${name}`,
  evidence: [],
  judge_cost_usd: null,
  judge_latency_ms: null,
  simulated: false,
  evaluator_version: '9fae24fa6aa203fd',
  ...more,
} satisfies Schema<'ResultOut'>)

export const caseDetail = (more: Partial<Schema<'RunCaseDetail'>> = {}, given: Partial<Schema<'CaseIn'>> = {}): Schema<'RunCaseDetail'> => ({
  run_case_id: 'rc-S015',
  run_id: 'r1',
  status: 'succeeded',
  case: {
    case_id: 'S015',
    input: 'Can the money go to a different card?',
    expected_output: 'Refunds always go back to the original payment method.',
    reference_context: [{ doc_id: 'refund-timing', text: 'Refunds go to the original payment method.' }],
    expected_tool_calls: null,
    tags: ['critical'],
    difficulty: 'medium',
    metadata: {},
    ...given,
  },
  output: 'Sorry, I could not find that.',
  response: { model: 'mock', retrieved: [], tool_calls: [] },
  latency_ms: 490,
  input_tokens: 172,
  output_tokens: 17,
  app_cost_usd: '0.0000941',
  error_kind: null,
  error_message: null,
  trace_id: 't1',
  simulated: true,
  results: [result('judge_correctness', 'fail')],
  ...more,
})

export const span = (id: string, startMs: number, duration: number, more: Partial<Schema<'SpanOut'>> = {}): Schema<'SpanOut'> => ({
  span_id: id,
  name: id,
  kind: 'other',
  status: 'ok',
  started_at: new Date(Date.UTC(2026, 11, 1, 10) + startMs).toISOString(),
  duration_ms: duration,
  attributes: {},
  orphan: false,
  children: [],
  ...more,
})

export const trace = (more: Partial<Schema<'TraceDetail'>> = {}): Schema<'TraceDetail'> => ({
  id: 't1',
  trace_id: 'request-77',
  name: 'answer question',
  status: 'ok',
  started_at: '2026-12-01T10:00:00Z',
  duration_ms: 490,
  model: 'mock',
  usage: { input_tokens: 172, output_tokens: 17 },
  simulated: true,
  input: 'Can the money go to a different card?',
  output: { output: 'No.', retrieved: [] },
  spans: [span('app call', 0, 490, { children: [span('search help articles', 0, 35), span('write answer', 35, 455)] })],
  ...more,
})

export const runItem = (id: string, more: Partial<Schema<'RunListItem'>> = {}): Schema<'RunListItem'> => ({
  id,
  status: 'completed',
  stop_reason: null,
  created_at: '2026-12-01T10:00:00Z',
  finished_at: '2026-12-01T10:01:00Z',
  dataset_version_id: 'v1',
  dataset: { name: 'support', version: 1 },
  config: { name: 'support-assistant', version: 2 },
  progress: { total: 100, pending: 0, running: 0, succeeded: 100, app_failed: 0, skipped: 0 },
  evaluators: { judge_correctness: { passed: 48, scored: 100 }, judge_groundedness: { passed: 65, scored: 100 }, forbidden_tools: { passed: 93, scored: 93 } },
  gate: 'fail',
  simulated: true,
  ...more,
})

export const metricDelta = (name: string, more: Partial<Schema<'MetricDelta'>> = {}): Schema<'MetricDelta'> => ({
  name, pairs: 100, baseline: 0.99, candidate: 0.48, delta: -0.51, ci_low: -0.6, ci_high: -0.41,
  wins: 0, losses: 51, ties: 49, verdict: 'regressed', note: '', ...more,
})

export const regression = (id: string, more: Partial<Schema<'Regression'>> = {}): Schema<'Regression'> => ({
  case_id: id, evaluator: 'judge_correctness', critical: false, drop: 1, rationale: `Worse in ${id}`,
  baseline_run_case_id: `b-${id}`, candidate_run_case_id: `c-${id}`, baseline_trace_id: null, candidate_trace_id: null, ...more,
})

export const comparison = (more: Partial<Schema<'Comparison'>> = {}): Schema<'Comparison'> => ({
  baseline_run_id: 'r0', candidate_run_id: 'r1', baseline_status: 'completed', paired_cases: 100, excluded: [],
  metrics: [metricDelta('judge_correctness')], regressions: [], p95_ratio: 1.05, latency_pairs: 100, simulated: true, ...more,
})
