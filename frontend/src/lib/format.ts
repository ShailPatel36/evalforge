/** Every number on screen goes through here, so a missing value can never look like a zero. */
export const MISSING = 'Not available'
type Maybe = number | null | undefined
const known = (x: Maybe): x is number => x !== null && x !== undefined && Number.isFinite(x)

const round = (x: number, digits: number) => Math.round(x * 10 ** digits) / 10 ** digits || 0

/* `extra` asks for that many more digits than usual, for numbers that are held against a limit. */

export const count = (x: Maybe) => (known(x) ? x.toLocaleString('en-US') : MISSING)

export const rate = (passed: Maybe, scored: Maybe) =>
  known(passed) && known(scored) && scored > 0 ? `${count(passed)} of ${count(scored)}` : MISSING

export function percent(x: Maybe, extra = 0) {
  if (!known(x)) return MISSING
  const digits = 1 + extra
  let shown = round(x * 100, digits)
  if (shown >= 100 && x < 1) shown = round(100 - 10 ** -digits, digits)
  if (shown <= 0 && x > 0) shown = 10 ** -digits
  return `${shown}%`
}

/** A change between two rates. -0.51 is -51 points. */
export function points(delta: Maybe, extra = 0) {
  if (!known(delta)) return MISSING
  const shown = round(delta * 100, 1 + extra)
  return `${shown > 0 ? '+' : ''}${shown} ${Math.abs(shown) === 1 ? 'point' : 'points'}`
}

/** Both ends of an interval between rates, in points. */
export const range = (low: number, high: number) => [low, high].map((x) => round(x * 100, 1)).join(' to ')

/** A ratio. 1.05 is 1.05 times as much. */
export const times = (x: Maybe, what: string, extra = 0) => (known(x) ? `${round(x, 2 + extra)} times ${what}` : MISSING)

export function ms(x: Maybe) {
  if (!known(x)) return MISSING
  if (x > 0 && x < 1) return 'under 1 ms'
  return x < 10_000 ? `${Math.round(x).toLocaleString('en-US')} ms` : `${(x / 1000).toFixed(1)} s`
}

/** From 0 to 1. */
export const score = (x: Maybe) => (known(x) ? x.toLocaleString('en-US', { maximumFractionDigits: 2 }) : MISSING)

/** What a trace says it used. An app may report neither number. */
export function tokens(usage: { input_tokens?: unknown; output_tokens?: unknown }) {
  const [sent, received] = [usage.input_tokens, usage.output_tokens].map((x) => (typeof x === 'number' ? x : null))
  return known(sent) || known(received) ? `${count(sent)} / ${count(received)}` : MISSING
}

/** The API sends money as text, to keep every digit. */
export function usd(x: string | number | null | undefined, extra = 0) {
  if (x === null || x === undefined || !Number.isFinite(Number(x))) return MISSING
  const value = Number(x)
  const digits = value > 0 && value < 0.1 ? { maximumSignificantDigits: 3 + extra } : { minimumFractionDigits: 2, maximumFractionDigits: 2 + extra }
  return `$${value.toLocaleString('en-US', digits)}`
}

export const when = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short' }) : MISSING
