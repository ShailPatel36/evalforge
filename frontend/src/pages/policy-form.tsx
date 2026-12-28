import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import type { Schema } from '../api/client'
import { useApi, useGet, useProject } from '../api/queries'
import { ErrorNotice, Field, Loading, Missing, PageHeading, fieldError, isMissing } from '../components/ui'
import type { Policy } from '../lib/gate'
import { evaluatorName } from '../lib/names'
import { NotAllowed } from './not-allowed'

const number = (text: string) => (/^\d*\.?\d+$/.test(text.trim()) ? Number(text) : NaN)
/** 0.95 as typed text, "95", without the noise of binary fractions. */
const asPercent = (x: number) => String(Number((x * 100).toFixed(6)))
const asRate = (text: string) => Number((number(text) / 100).toFixed(8))
/** The gate takes 0.85, people write 85%. A value under 1% is most likely the first typed as the second. */
const looksLikeRate = (text: string) => number(text) > 0 && number(text) < 1

function PercentField({ label, hint, value, error, kept, onChange, onKeep }: {
  label: string
  hint?: string
  value: string
  error?: string
  kept: boolean
  onChange: (value: string) => void
  onKeep: () => void
}) {
  const meant = asPercent(number(value))
  return (
    <div className="field">
      <Field label={`${label} (%)`} hint={hint} error={error}>
        {(p) => <input {...p} inputMode="decimal" autoComplete="off" value={value} onChange={(e) => onChange(e.target.value)} />}
      </Field>
      {looksLikeRate(value) && !kept && (
        <div className="notice" role="status">
          <p>{`${value.trim()}% is less than 1%. Did you mean ${meant}%?`}</p>
          <div className="actions">
            <button type="button" onClick={() => onChange(meant)}>{`Use ${meant}%`}</button>
            <button type="button" onClick={onKeep}>{`Keep ${value.trim()}%`}</button>
          </div>
        </div>
      )}
    </div>
  )
}

const RANGE = 'Enter a number from 0 to 100.'
const outside = (text: string) => !(number(text) >= 0 && number(text) <= 100)

function Form({ from, next, evaluators }: { from?: Schema<'VersionedOut'>; next?: number; evaluators: Schema<'EvaluatorInfo'>[] }) {
  const api = useApi()
  const { project } = useProject()
  const client = useQueryClient()
  const navigate = useNavigate()
  const old = from?.body as Policy | undefined
  const names = [...new Set([...Object.keys(old?.min_pass_rate ?? {}), ...evaluators.map((e) => e.name)])]
  const optional = (x: number | string | null | undefined) => (x == null ? '' : String(x))
  const [name, setName] = useState(from?.name ?? '')
  const [rates, setRates] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(old?.min_pass_rate ?? {}).map(([n, x]) => [n, asPercent(x)])))
  const [coverage, setCoverage] = useState(asPercent(old?.min_coverage ?? 0.95))
  const [errors, setErrors] = useState(asPercent(old?.max_eval_error_rate ?? 0.02))
  const [drop, setDrop] = useState(optional(old?.max_regression_points))
  const [slower, setSlower] = useState(optional(old?.max_p95_ratio))
  const [cost, setCost] = useState(optional(old?.max_avg_cost_usd))
  const [tag, setTag] = useState(old?.critical_tag ?? 'critical')
  const [noTools, setNoTools] = useState(old?.forbid_tool_violations ?? false)
  const [kept, setKept] = useState<string[]>([])
  const [tried, setTried] = useState(false)

  const save = useMutation({
    mutationFn: () => api.post('/gate-policies', {
      body: {
        name: name.trim(),
        min_pass_rate: Object.fromEntries(Object.entries(rates).filter(([, x]) => x.trim()).map(([n, x]) => [n, asRate(x)])),
        max_regression_points: drop.trim() ? number(drop) : null,
        max_p95_ratio: slower.trim() ? number(slower) : null,
        max_avg_cost_usd: cost.trim() || null,
        max_eval_error_rate: asRate(errors),
        min_coverage: asRate(coverage),
        critical_tag: tag.trim(),
        forbid_tool_violations: noTools,
      },
    }),
    onSuccess: (policy) => {
      void client.invalidateQueries({ queryKey: [project.id, '/gate-policies'] })
      const label = `${policy.name} v${policy.version}`
      const existed = next !== undefined && policy.version < next
      const saved = existed ? `These rules are already saved as ${label}, so no new version was made.` : `${label} is saved.`
      void navigate(`/p/${project.id}/policies`, { state: { saved } })
    },
  })

  const wrong = {
    name: name.trim() ? undefined : 'Enter a name.',
    coverage: outside(coverage) ? RANGE : undefined,
    errors: outside(errors) ? RANGE : undefined,
    drop: drop.trim() && outside(drop) ? RANGE : undefined,
    slower: slower.trim() && !(number(slower) > 0) ? 'Enter a number above 0, such as 1.2.' : undefined,
    cost: cost.trim() && Number.isNaN(number(cost)) ? 'Enter an amount in dollars, such as 0.002.' : undefined,
    tag: tag.trim() ? undefined : 'Enter a tag.',
  }
  const wrongRates = Object.fromEntries(Object.entries(rates).filter(([, x]) => x.trim() && outside(x)).map(([n]) => [n, RANGE]))
  const unsure = [...Object.entries(rates), ['coverage', coverage] as const, ['errors', errors] as const]
    .some(([field, x]) => looksLikeRate(x) && !kept.includes(field))
  const submit = (event: FormEvent) => {
    event.preventDefault()
    setTried(true)
    if (!Object.values(wrong).some(Boolean) && !Object.keys(wrongRates).length && !unsure) save.mutate()
  }
  const shown = (field: keyof typeof wrong, sent: string) => (tried ? wrong[field] : undefined) ?? fieldError(save.error, sent)
  const percent = (field: string, set: (x: string) => void) => ({
    kept: kept.includes(field),
    onKeep: () => setKept([...kept, field]),
    onChange: (x: string) => { setKept(kept.filter((k) => k !== field)); set(x) },
  })
  return (
    <form className="page-form" onSubmit={submit} noValidate>
      {from && next !== undefined && (
        <p className="notice">{`Saving creates version ${next}. Version ${from.version} and every decision made with it stay as they are.`}</p>
      )}
      <Field label="Name" error={shown('name', 'name')}>
        {(p) => <input {...p} maxLength={200} readOnly={Boolean(from)} value={name} onChange={(e) => setName(e.target.value)} />}
      </Field>
      <fieldset>
        <legend>Lowest pass rate</legend>
        <p className="hint">Leave a field empty for no limit. If all are empty, the other rules cover every evaluator the run used.</p>
        <div className="field-grid">
          {names.map((n) => (
            <PercentField key={n} label={evaluatorName(n)} value={rates[n] ?? ''}
              error={(tried ? wrongRates[n] : undefined) ?? fieldError(save.error, `min_pass_rate.${n}`)}
              {...percent(n, (x) => setRates({ ...rates, [n]: x }))} />
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend>Trust in the measurement</legend>
        <div className="field-grid">
          <PercentField label="Fewest cases answered and scored" value={coverage} error={shown('coverage', 'min_coverage')} {...percent('coverage', setCoverage)} />
          <PercentField label="Most evaluation errors allowed" value={errors} error={shown('errors', 'max_eval_error_rate')} {...percent('errors', setErrors)} />
        </div>
      </fieldset>
      <fieldset>
        <legend>Compared with a baseline</legend>
        <p className="hint">With either limit set, a gate check needs a baseline run.</p>
        <div className="field-grid">
          <Field label="Largest drop from the baseline (points)" hint="From 90% to 87% is 3 points. Empty means no limit." error={shown('drop', 'max_regression_points')}>
            {(p) => <input {...p} inputMode="decimal" value={drop} onChange={(e) => setDrop(e.target.value)} />}
          </Field>
          <Field label="Highest latency p95 (times the baseline)" hint="1.2 allows 20% slower. Empty means no limit." error={shown('slower', 'max_p95_ratio')}>
            {(p) => <input {...p} inputMode="decimal" value={slower} onChange={(e) => setSlower(e.target.value)} />}
          </Field>
        </div>
      </fieldset>
      <fieldset>
        <legend>Cost and safety</legend>
        <div className="field-grid">
          <Field label="Highest app cost per case (US dollars, estimated)" hint="Empty means no limit." error={shown('cost', 'max_avg_cost_usd')}>
            {(p) => <input {...p} inputMode="decimal" value={cost} onChange={(e) => setCost(e.target.value)} />}
          </Field>
          <Field label="Critical tag" hint="Every case with this tag must pass." error={shown('tag', 'critical_tag')}>
            {(p) => <input {...p} value={tag} onChange={(e) => setTag(e.target.value)} />}
          </Field>
        </div>
        <label className="check">
          <input type="checkbox" checked={noTools} onChange={(e) => setNoTools(e.target.checked)} /> Block if any case calls a forbidden tool
        </label>
      </fieldset>
      {save.isError && <ErrorNotice error={save.error} />}
      <div className="actions">
        <button type="submit" className="primary" disabled={save.isPending}>Save policy</button>
        <Link className="button" to={`/p/${project.id}/policies`}>Cancel</Link>
      </div>
    </form>
  )
}

export function PolicyFormPage() {
  const { canWrite } = useProject()
  const [search] = useSearchParams()
  const id = search.get('from') ?? ''
  const from = useGet('/gate-policies/{policy_id}', { path: { policy_id: id } }, { enabled: id !== '' })
  const newest = useGet('/gate-policies', { query: { name: from.data?.name, limit: 1 } }, { enabled: from.data !== undefined })
  const evaluators = useGet('/evaluators')
  const error = from.error ?? newest.error ?? evaluators.error
  if (!canWrite) return <NotAllowed title="New policy" />
  if (isMissing(from.error)) return <Missing what="Policy" />
  const ready = evaluators.data && (!id || (from.data && newest.data))
  return (
    <>
      <PageHeading title={from.data ? `New version of ${from.data.name}` : 'New policy'} />
      {error && <ErrorNotice error={error} />}
      {ready ? (
        <Form from={from.data} next={from.data && (newest.data?.items[0]?.version ?? from.data.version) + 1} evaluators={evaluators.data} />
      ) : !error && <Loading what="the form" />}
    </>
  )
}
