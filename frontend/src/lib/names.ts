import type { Schema } from '../api/client'

const NAMES: Record<string, string> = {
  judge_correctness: 'Correctness',
  judge_groundedness: 'Groundedness',
  judge_relevance: 'Relevance',
  judge_policy: 'Policy',
  judge_context_relevance: 'Context relevance',
  regex: 'Regular expression',
  json_schema: 'JSON schema',
}

/** "tool_arguments" reads as "Tool arguments". */
export const evaluatorName = (name: string) =>
  NAMES[name] ?? (name.charAt(0).toUpperCase() + name.slice(1)).replaceAll('_', ' ')

const STOP_REASONS: Record<string, string> = {
  quota_exhausted: 'The daily limit for model calls was reached.',
  cost_ceiling: "The run's cost limit was reached.",
  token_ceiling: "The run's token limit was reached.",
  cost_unknown: 'A cost limit is set, but the cost of a case could not be estimated.',
  judge_unavailable: 'The model that scores answers could not be reached.',
  setup_error: 'The run could not start with this configuration.',
  internal_error: 'EvalForge had a problem while running it.',
}
export const stopReason = (reason: string) => STOP_REASONS[reason] ?? `Reason: ${reason.replaceAll('_', ' ')}.`

export type CauseKind = Schema<'Cause'>['kind']
export const CAUSES: Record<CauseKind, string> = {
  app_failed: 'App failed',
  retrieval_miss: 'Right document not found',
  unsupported_claim: 'Claim without support',
  wrong_tool_use: 'Wrong tool use',
  wrong_answer: 'Wrong result, with no earlier cause',
  not_known: 'Cause not known',
  other_check: 'Another check failed',
}

export type Question = Schema<'RatingOut'>['question']
export type Verdict = Schema<'RatingOut'>['verdict']
export const QUESTIONS: Record<Question, { name: string; ask: string; hint?: string }> = {
  correctness: { name: 'Correct', ask: 'Is the answer correct?' },
  groundedness: { name: 'Supported', ask: 'Is every claim in it supported?', hint: 'By the documents the app found or what its tools returned.' },
}
export type Which = NonNullable<Schema<'ReviewSetIn'>['select']>
export const WHICH: Record<Which, string> = {
  all: 'All answers',
  failed: 'Answers that failed a check',
  disputed: 'Unclear answers: an evaluation error, or a score close to the pass mark',
}
export const VERDICTS: Record<Verdict, string> = { pass: 'Yes', fail: 'No', unsure: 'Cannot tell' }

/** "app_failed in candidate" reads as "App failed in the candidate". */
export function excludedReason(reason: string) {
  const text = reason.replace(/^succeeded/, 'answered').replaceAll('_', ' ').replace(/ in (?=baseline|candidate)/, ' in the ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

const ERROR_KINDS: Record<string, string> = {
  timeout: 'timeout',
  rate_limited: 'rate limited',
  unavailable: 'unreachable',
  bad_response: 'unusable reply',
  app_error: 'error in the app',
}
export const errorKind = (kind: string) => ERROR_KINDS[kind] ?? kind
