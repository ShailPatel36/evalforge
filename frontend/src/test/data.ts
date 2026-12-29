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
  const m = { errors: 0, missing: 0, not_applicable: 0, overridden: 0, pass_rate_with_overrides: null, ...more }
  const scored = passed + failed
  const applicable = scored + m.errors + m.missing
  return {
    ...m,
    passed,
    failed,
    pass_rate: scored ? passed / scored : null,
    mean_score: more.mean_score ?? (scored ? passed / scored : null),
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
      failed_cases: 0,
      causes: {},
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
  causes: [],
  ...more,
} satisfies Schema<'RunCaseRow'>)

export const cases = (items: Schema<'RunCaseRow'>[], matched = items.length, total = 100, next: string | null = null) =>
  ({ items, matched, total, next_cursor: next } satisfies Schema<'RunCasePage'>)

export const result = (name: string, status: string, more: Partial<Schema<'ResultOut'>> = {}) => ({
  id: `res-${name}`,
  name,
  status,
  score: status === 'pass' ? 1 : status === 'fail' ? 0 : null,
  rationale: `Reason for ${name}`,
  evidence: [],
  judge_cost_usd: null,
  judge_latency_ms: null,
  simulated: false,
  evaluator_version: '9fae24fa6aa203fd',
  overrides: [],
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
  causes: [],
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

export const POLICY_BODY = {
  name: 'support-release', min_pass_rate: { judge_correctness: 0.85 }, max_regression_points: 3, max_p95_ratio: 1.2,
  max_avg_cost_usd: null, max_eval_error_rate: 0.02, min_coverage: 0.95, critical_tag: 'critical', forbid_tool_violations: true,
}
export const versioned = (id: string, name: string, version: number, body: Record<string, unknown>): Schema<'VersionedOut'> => ({
  id, name, version, body, content_hash: 'h', created_at: '2026-12-01T09:00:00Z',
})

export const gateResult = (more: Partial<Schema<'GateOut'>> = {}): Schema<'GateOut'> => ({
  id: 'g1',
  passed: false,
  checks: [
    { name: 'run_completed', status: 'pass', actual: null, limit: null, reason: 'The candidate run is completed' },
    { name: 'min_pass_rate:judge_correctness', status: 'fail', actual: 0.48, limit: 0.85, reason: '0.48, needs at least 0.85' },
    { name: 'max_avg_cost_usd', status: 'unavailable', actual: null, limit: 0.001, reason: "The app's cost is not known for every answered case" },
    { name: 'max_regression_points:judge_correctness', status: 'fail', actual: -51, limit: -3, reason: '-51, needs at least -3' },
    { name: 'max_p95_ratio', status: 'pass', actual: 1.0621, limit: 1.2, reason: '1.0621, needs at most 1.2' },
    { name: 'critical_cases', status: 'fail', actual: 2, limit: 0, reason: 'Did not pass: S009, S015' },
  ],
  policy_id: 'pol1', dataset_version_id: 'v1', candidate_run_id: 'r1', baseline_run_id: 'r0',
  candidate_config_id: 'c1', baseline_config_id: 'c0', simulated: true, created_at: '2026-12-01T11:00:00Z',
  ...more,
})

export const EVALUATORS: Schema<'EvaluatorInfo'>[] = [
  { name: 'regex', kind: 'rule', description: 'The answer must match a regular expression.', params_schema: { type: 'object', additionalProperties: false, required: ['pattern'], properties: { pattern: { type: 'string', title: 'Pattern' } } } },
  { name: 'retrieval_recall', kind: 'rule', description: 'The search must find the right documents.', params_schema: { type: 'object', additionalProperties: false, properties: { k: { anyOf: [{ type: 'integer', minimum: 1 }, { type: 'null' }], default: null, title: 'Top K', description: 'How many documents count. All of them if left empty.' } } } },
  { name: 'citation_validity', kind: 'rule', description: 'Every source must be one the app found.', params_schema: { type: 'object', additionalProperties: false, properties: { required: { type: 'boolean', title: 'Required', default: false, description: 'Yes: an answer that names no source fails.' } } } },
  { name: 'numeric_tolerance', kind: 'rule', description: 'Every number must appear.', params_schema: { type: 'object', additionalProperties: false, properties: { tolerance: { type: 'number', title: 'Tolerance', default: 0, minimum: 0 } } } },
  { name: 'required_terms', kind: 'rule', description: 'The answer must contain every term.', params_schema: { type: 'object', additionalProperties: false, properties: { terms: { type: 'array', items: { type: 'string' }, title: 'Terms', default: [], description: 'Those named in a case are added.' } } } },
  { name: 'json_schema', kind: 'rule', description: 'The answer must be JSON that fits a schema.', params_schema: { type: 'object', additionalProperties: false, required: ['schema'], properties: { schema: { type: 'object', title: 'Schema', additionalProperties: true } } } },
  { name: 'no_promises', kind: 'custom', description: 'The answer must not promise too much.', params_schema: { type: 'object', additionalProperties: false, properties: {} } },
  { name: 'judge_correctness', kind: 'judge', description: 'A judge compares the answer with the expected output.', params_schema: { type: 'object', additionalProperties: false, properties: { pass_mark: { type: 'number', title: 'Pass Mark', default: 0.7, minimum: 0, maximum: 1 } } } },
]

export const datasetVersion = (id: string, number: number, more: Partial<Schema<'VersionOut'>> = {}): Schema<'VersionOut'> => ({
  id, dataset_id: 'd1', number, status: 'draft', split: 'holdout', case_count: 2, content_hash: 'abcdef1234567890', ...more,
})
export const testCase = (id: string, more: Partial<Schema<'CaseIn'>> = {}): Schema<'CaseIn'> => ({
  case_id: id, input: `Question ${id}`, expected_output: `Answer ${id}`, reference_context: [], expected_tool_calls: null,
  tags: ['help'], difficulty: 'easy', metadata: {}, ...more,
})

export const reviewSet = (more: Partial<Schema<'ReviewSetOut'>> = {}): Schema<'ReviewSetOut'> => ({
  id: 's1', name: 'calibration', questions: ['correctness', 'groundedness'], reviewers: ['Ann', 'Bo'],
  created_at: '2026-12-01T10:00:00Z', items: 3, progress: { Ann: 1, Bo: 0 }, select: 'all', finished_at: null, ...more,
})
export const reviewRow = (position: number, more: Partial<Schema<'ReviewItemRow'>> = {}): Schema<'ReviewItemRow'> => ({
  id: `i${position}`, position, input: `Question ${position}?`, rated: false, needs_decision: null, ...more,
})
export const rating = (reviewer: string, question: 'correctness' | 'groundedness', verdict: 'pass' | 'fail' | 'unsure', note = ''): Schema<'RatingOut'> => ({
  reviewer, question, verdict, note, created_at: '2026-12-01T12:00:00Z',
})
export const reviewItem = (position: number, more: Partial<Schema<'ReviewItemOut'>> = {}): Schema<'ReviewItemOut'> => ({
  id: `i${position}`, set_id: 's1', set_name: 'calibration', position, total: 3, questions: ['correctness', 'groundedness'],
  input: `Question ${position}?`, expected_output: 'Within 5 working days.', reference_context: [{ doc_id: 'refund-timing', text: 'Refunds take 5 working days.' }],
  retrieved: [{ doc_id: 'returns-policy', text: 'Returns are free.' }], tool_calls: [], output: `Answer number ${position}`,
  own: [], others: null, final: null, needs_decision: null, finished: false, ...more,
})
type Judge = Schema<'JudgeAgreement'>
export const judge = (more: Partial<Judge> = {}): Judge => ({
  evaluator: 'judge_correctness', evaluator_version_id: 'v1', judge_model: 'mock', simulated: true, status: 'done',
  n: 40, agree: 30, rate: 0.75, rate_low: 0.6, rate_high: 0.875, kappa: 0.4667, kappa_low: 0.18, kappa_high: 0.72,
  both_pass: 20, both_fail: 10, only_judge_passes: 7, only_person_passes: 3, note: '',
  unrated: 0, undecided: 0, unsure: 0, judge_error: 0, not_judged: 0,
  differences: [{ item_id: 'i2', position: 2, input: 'Question 2?', judge: 'pass', person: 'fail', judge_reason: 'All terms match', run_id: 'r1', run_case_id: 'rc9' }],
  ...more,
})
export const agreement = (questions: Schema<'QuestionAgreement'>[], more: Partial<Schema<'AgreementOut'>> = {}): Schema<'AgreementOut'> => ({
  set_id: 's1', set_name: 'calibration', items: 40, reviewers: ['Ann', 'Bo'], questions,
  progress: { Ann: 40, Bo: 40 }, select: 'all', finished_at: '2026-12-02T10:00:00Z', ...more,
})
export const proposal = (more: Partial<Schema<'ProposalOut'>> = {}): Schema<'ProposalOut'> => ({
  id: 'cp1', trace_id: 't1', dataset_id: 'd1', dataset_name: 'support', case: testCase('case-3fa9c1'), note: 'Promises too much', proposed_by: 'Ann',
  created_at: '2026-12-01T10:00:00Z', status: 'proposed', decided_by: null, decision_note: '', decided_at: null, version_id: null, version_number: null, ...more,
})
