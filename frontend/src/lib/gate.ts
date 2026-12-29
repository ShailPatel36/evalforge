import type { Schema } from '../api/client'
import { MISSING, count, percent, points, times, usd } from './format'
import { evaluatorName } from './names'

export type Policy = Schema<'PolicyIn'>
type Check = Schema<'Check'>
interface Kind { title: string; show: (x: number, extra?: number) => string; needs?: (limit: number) => string }
/** Enough extra digits to show a limit exactly as it was saved. */
const EXACT = 7
const atLeast = (show: Kind['show']) => (limit: number) => `Needs at least ${show(limit, EXACT)}`
const atMost = (show: Kind['show']) => (limit: number) => `Needs at most ${show(limit, EXACT)}`
const ratio = (x: number, extra?: number) => times(x, 'the baseline', extra)

const value = (shown: string) => Number(shown.replace(/[^\d.-]/g, ''))
/** Rounded as usual, unless that would hide on which side of the limit the number is. */
function beside(limit: number | null, actual: number, show: Kind['show']) {
  if (limit === null) return show(actual)
  const side = Math.sign(actual - limit)
  for (let extra = 0; extra < EXACT; extra++) {
    const shown = show(actual, extra)
    if (Math.sign(value(shown) - value(show(limit, EXACT))) === side) return shown
  }
  return show(actual, EXACT)
}

const KINDS: Record<string, Kind> = {
  dataset_coverage: { title: 'Dataset cases answered', show: percent, needs: atLeast(percent) },
  min_pass_rate: { title: 'pass rate', show: percent, needs: atLeast(percent) },
  min_coverage: { title: 'cases scored', show: percent, needs: atLeast(percent) },
  max_eval_error_rate: { title: 'evaluation errors', show: percent, needs: atMost(percent) },
  max_regression_points: {
    title: 'change from the baseline',
    show: (x, extra) => points(x / 100, extra),
    needs: (limit) => (limit === 0 ? 'May not be lower than the baseline' : `No more than ${points(-limit / 100, EXACT).slice(1)} lower than the baseline`),
  },
  max_p95_ratio: { title: 'Latency p95', show: ratio, needs: atMost(ratio) },
  max_avg_cost_usd: { title: 'App cost per case, estimated', show: usd, needs: atMost(usd) },
  forbidden_tools: { title: 'Cases that called a forbidden tool', show: (x) => count(x), needs: atMost((x) => count(x)) },
  critical_cases: { title: 'Critical cases that did not pass', show: (x) => count(x) },
}
const YES_NO: Record<string, string> = { run_completed: 'Run finished', baseline_completed: 'Baseline run finished' }

/** One gate check in words. The API sends plain numbers, whatever they measure. */
export function describeCheck(check: Check) {
  const yesNo = YES_NO[check.name]
  if (yesNo) return { title: yesNo, actual: check.status === 'pass' ? 'Yes' : 'No', limit: 'Yes', reason: check.reason }
  const [name = '', evaluator] = check.name.split(':')
  const kind = KINDS[name] ?? { title: name.replaceAll('_', ' '), show: (x: number) => String(x) }
  const measured = check.actual !== null && check.limit !== null && / needs at (least|most) /.test(check.reason)
  return {
    title: evaluator ? `${evaluatorName(evaluator)}: ${kind.title}` : kind.title,
    actual: check.actual === null ? MISSING : beside(check.limit, check.actual, kind.show),
    limit: check.limit === null ? 'None' : kind.show(check.limit, EXACT),
    reason: measured && kind.needs ? kind.needs(check.limit!) : check.reason,
  }
}

const ORDER = { fail: 0, unavailable: 0, pass: 1 }
/** What blocks the release comes first. Otherwise the API's order stays. */
export const blockingFirst = (checks: Check[]) => [...checks].sort((a, b) => ORDER[a.status] - ORDER[b.status])

export const needsBaseline = (policy: Policy) => policy.max_regression_points != null || policy.max_p95_ratio != null

export function policyRules(policy: Policy) {
  const rules = Object.entries(policy.min_pass_rate).map(([name, x]) => `${evaluatorName(name)} must pass at least ${percent(x, EXACT)} of scored cases.`)
  rules.push(`At least ${percent(policy.min_coverage, EXACT)} of cases must be answered and scored.`)
  rules.push(`Evaluation errors may be at most ${percent(policy.max_eval_error_rate, EXACT)}.`)
  if (policy.max_regression_points != null) rules.push(`A pass rate may be at most ${points(policy.max_regression_points / 100, EXACT).replace('+', '')} below the baseline.`)
  if (policy.max_p95_ratio != null) rules.push(`Latency p95 may be at most ${ratio(policy.max_p95_ratio, EXACT)}.`)
  if (policy.max_avg_cost_usd != null) rules.push(`The app may cost at most ${usd(policy.max_avg_cost_usd, EXACT)} per case, estimated.`)
  if (policy.forbid_tool_violations) rules.push('No case may call a forbidden tool.')
  rules.push(`Every case tagged ${policy.critical_tag ?? 'critical'} must pass.`)
  return rules
}
