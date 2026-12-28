import type { Schema } from '../api/client'
import { MISSING, count, percent, points, times, usd } from './format'
import { evaluatorName } from './names'

export type Policy = Schema<'PolicyIn'>
type Check = Schema<'Check'>
interface Kind { title: string; show: (x: number) => string; needs?: (limit: number) => string }
const atLeast = (show: Kind['show']) => (limit: number) => `Needs at least ${show(limit)}`
const atMost = (show: Kind['show']) => (limit: number) => `Needs at most ${show(limit)}`
const ratio = (x: number) => times(x, 'the baseline')

const KINDS: Record<string, Kind> = {
  dataset_coverage: { title: 'Dataset cases answered', show: percent, needs: atLeast(percent) },
  min_pass_rate: { title: 'pass rate', show: percent, needs: atLeast(percent) },
  min_coverage: { title: 'cases scored', show: percent, needs: atLeast(percent) },
  max_eval_error_rate: { title: 'evaluation errors', show: percent, needs: atMost(percent) },
  max_regression_points: {
    title: 'change from the baseline',
    show: (x) => points(x / 100),
    needs: (limit) => (limit === 0 ? 'May not be lower than the baseline' : `No more than ${points(-limit / 100).slice(1)} lower than the baseline`),
  },
  max_p95_ratio: { title: 'Latency p95', show: ratio, needs: atMost(ratio) },
  max_avg_cost_usd: { title: 'App cost per case, estimated', show: usd, needs: atMost(usd) },
  forbidden_tools: { title: 'Cases that called a forbidden tool', show: count, needs: atMost(count) },
  critical_cases: { title: 'Critical cases that did not pass', show: count },
}
const YES_NO: Record<string, string> = { run_completed: 'Run finished', baseline_completed: 'Baseline run finished' }

/** One gate check in words. The API sends plain numbers, whatever they measure. */
export function describeCheck(check: Check) {
  const yesNo = YES_NO[check.name]
  if (yesNo) return { title: yesNo, actual: check.status === 'pass' ? 'Yes' : 'No', limit: 'Yes', reason: check.reason }
  const [name = '', evaluator] = check.name.split(':')
  const kind = KINDS[name] ?? { title: name.replaceAll('_', ' '), show: String }
  const measured = check.actual !== null && check.limit !== null && / needs at (least|most) /.test(check.reason)
  return {
    title: evaluator ? `${evaluatorName(evaluator)}: ${kind.title}` : kind.title,
    actual: check.actual === null ? MISSING : kind.show(check.actual),
    limit: check.limit === null ? 'None' : kind.show(check.limit),
    reason: measured && kind.needs ? kind.needs(check.limit!) : check.reason,
  }
}

const ORDER = { fail: 0, unavailable: 0, pass: 1 }
/** What blocks the release comes first. Otherwise the API's order stays. */
export const blockingFirst = (checks: Check[]) => [...checks].sort((a, b) => ORDER[a.status] - ORDER[b.status])

export const needsBaseline = (policy: Policy) => policy.max_regression_points != null || policy.max_p95_ratio != null

export function policyRules(policy: Policy) {
  const rules = Object.entries(policy.min_pass_rate).map(([name, x]) => `${evaluatorName(name)} must pass at least ${percent(x)} of scored cases.`)
  rules.push(`At least ${percent(policy.min_coverage)} of cases must be answered and scored.`)
  rules.push(`Evaluation errors may be at most ${percent(policy.max_eval_error_rate)}.`)
  if (policy.max_regression_points != null) rules.push(`A pass rate may be at most ${points(policy.max_regression_points / 100).replace('+', '')} below the baseline.`)
  if (policy.max_p95_ratio != null) rules.push(`Latency p95 may be at most ${ratio(policy.max_p95_ratio)}.`)
  if (policy.max_avg_cost_usd != null) rules.push(`The app may cost at most ${usd(policy.max_avg_cost_usd)} per case, estimated.`)
  if (policy.forbid_tool_violations) rules.push('No case may call a forbidden tool.')
  rules.push(`Every case tagged ${policy.critical_tag ?? 'critical'} must pass.`)
  return rules
}
