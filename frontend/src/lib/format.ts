/** Every number on screen goes through here, so a missing value can never look like a zero. */
export const MISSING = 'Not available'
type Maybe = number | null | undefined
const known = (x: Maybe): x is number => x !== null && x !== undefined && Number.isFinite(x)

export const count = (x: Maybe) => (known(x) ? x.toLocaleString('en-US') : MISSING)

export const rate = (passed: Maybe, scored: Maybe) =>
  known(passed) && known(scored) && scored > 0 ? `${count(passed)} of ${count(scored)}` : MISSING

export function percent(x: Maybe) {
  if (!known(x)) return MISSING
  let shown = Math.round(x * 1000) / 10
  if (shown >= 100 && x < 1) shown = 99.9
  if (shown <= 0 && x > 0) shown = 0.1
  return `${shown}%`
}

/** A change between two rates. -0.51 is -51 points. */
export function points(delta: Maybe) {
  if (!known(delta)) return MISSING
  const shown = Math.round(delta * 1000) / 10 || 0
  return `${shown > 0 ? '+' : ''}${shown} ${Math.abs(shown) === 1 ? 'point' : 'points'}`
}

/** Both ends of an interval between rates, in points. */
export const range = (low: number, high: number) => [low, high].map((x) => Math.round(x * 1000) / 10 || 0).join(' to ')

/** A ratio. 1.05 is 1.05 times as much. */
export const times = (x: Maybe, what: string) => (known(x) ? `${Math.round(x * 100) / 100} times ${what}` : MISSING)

export function ms(x: Maybe) {
  if (!known(x)) return MISSING
  if (x > 0 && x < 1) return 'under 1 ms'
  return x < 10_000 ? `${Math.round(x).toLocaleString('en-US')} ms` : `${(x / 1000).toFixed(1)} s`
}

/** From 0 to 1. */
export const score = (x: Maybe) => (known(x) ? x.toLocaleString('en-US', { maximumFractionDigits: 2 }) : MISSING)

/** What a trace says it used. An app may report neither number. */
export function tokens(usage: Record<string, unknown>) {
  const [sent, received] = [usage.input_tokens, usage.output_tokens].map((x) => (typeof x === 'number' ? x : null))
  return known(sent) || known(received) ? `${count(sent)} / ${count(received)}` : MISSING
}

/** The API sends money as text, to keep every digit. */
export function usd(x: string | number | null | undefined) {
  if (x === null || x === undefined || !Number.isFinite(Number(x))) return MISSING
  const value = Number(x)
  const digits = value > 0 && value < 0.1 ? { maximumSignificantDigits: 3 } : { minimumFractionDigits: 2, maximumFractionDigits: 2 }
  return `$${value.toLocaleString('en-US', digits)}`
}

export const when = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short' }) : MISSING
