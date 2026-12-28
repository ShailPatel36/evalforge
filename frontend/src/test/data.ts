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
