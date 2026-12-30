import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate, useParams, useSearchParams } from 'react-router'
import type { Schema } from '../api/client'
import { useApi, useGet, useProject } from '../api/queries'
import { PlainText } from '../components/PlainText'
import { ErrorNotice, Field, Loading, Missing, PageHeading, Part, TableBox, isMissing } from '../components/ui'
import { rate } from '../lib/format'
import { QUESTIONS, VERDICTS, type Question, type Verdict } from '../lib/names'
import { Calls, Documents } from './run-case'

type Item = Schema<'ReviewItemOut'>
type Answers = Partial<Record<Question, Verdict>>
const ITEMS = '/review-sets/{set_id}/items'
const ITEM = '/review-items/{item_id}'
const CHOICES = Object.keys(VERDICTS) as Verdict[]

const KEYS_OFF = 'evalforge-number-keys-off'
/** Pages must let people turn off shortcuts of a single key: speech input can set them off by accident. */
function useNumberKeys() {
  const [on, setOn] = useState(() => localStorage.getItem(KEYS_OFF) === null)
  const change = (next: boolean) => {
    if (next) localStorage.removeItem(KEYS_OFF)
    else localStorage.setItem(KEYS_OFF, 'yes')
    setOn(next)
  }
  return [on, change] as const
}

const isTyping = (target: EventTarget | null) =>
  target instanceof HTMLElement && target.closest('textarea, select, input:not([type="radio"], [type="checkbox"])') !== null

/** What to go by. The judge uses the case's own documents too when the app found none, so people must as well. */
const hintFor = (question: Question, item: Item) =>
  question === 'groundedness' && !item.retrieved.length && item.reference_context.length
    ? 'The app found no documents, so go by the documents that hold the right answer, or by what its tools returned.'
    : QUESTIONS[question].hint

function QuestionChoice({ question, hint, name, value, firstKey, choices = CHOICES, error, onChange }: {
  question: Question
  hint: string
  name: string
  value: Verdict | undefined
  firstKey?: number // the number key of the first choice, if keys are in use
  choices?: Verdict[]
  error?: string
  onChange: (verdict: Verdict) => void
}) {
  const notes = [`${name}-hint`, error && `${name}-error`].filter(Boolean).join(' ')
  return (
    <fieldset className="question" aria-describedby={notes}>
      <legend>{QUESTIONS[question].ask}</legend>
      <p className="hint" id={`${name}-hint`}>{hint}</p>
      <div className="verdicts">
        {choices.map((verdict, i) => (
          <div key={verdict} className="verdict">
            <label className="check">
              <input type="radio" name={name} id={`${name}-${verdict}`} checked={value === verdict} onChange={() => onChange(verdict)}
                aria-describedby={verdict === 'unsure' ? undefined : `${name}-${verdict}-rule`} aria-keyshortcuts={firstKey ? String(firstKey + i) : undefined} />
              <span>{VERDICTS[verdict]}</span>{firstKey && <kbd aria-hidden="true">{firstKey + i}</kbd>}
            </label>
            {verdict !== 'unsure' && <p className="hint" id={`${name}-${verdict}-rule`}>{QUESTIONS[question].rules[verdict]}</p>}
          </div>
        ))}
      </div>
      {error && <p className="field-error" id={`${name}-error`}>{error}</p>}
    </fieldset>
  )
}

function useSave(item: Item, who: string) {
  const api = useApi()
  const client = useQueryClient()
  const { project } = useProject()
  return useMutation({
    mutationFn: ({ answers, note, final }: { answers: Answers; note: string; final: boolean }) =>
      api.post('/review-items/{item_id}/ratings', { path: { item_id: item.id }, body: { reviewer: who, answers: answers as Record<Question, Verdict>, note, final } }),
    onSuccess: (saved) => {
      client.setQueryData([project.id, ITEM, { path: { item_id: item.id }, query: { reviewer: who } }], saved)
      // Known here already, so the next answer opens without waiting for the list.
      client.setQueryData<Schema<'ReviewItemRow'>[]>([project.id, ITEMS, { path: { set_id: item.set_id }, query: { reviewer: who } }],
        (rows) => rows?.map((r) => (r.id === item.id ? { ...r, rated: true, needs_decision: saved.needs_decision } : r)))
      void client.invalidateQueries({ queryKey: [project.id, '/review-sets'] })
      void client.invalidateQueries({ queryKey: [project.id, '/review-sets/{set_id}'] })
      void client.invalidateQueries({ queryKey: [project.id, ITEMS] })
    },
  })
}

function RatingForm({ item, who, back, onSaved }: { item: Item; who: string; back: string | null; onSaved: () => void }) {
  const [answers, setAnswers] = useState<Answers>(() => Object.fromEntries(item.own.map((r) => [r.question, r.verdict])))
  const [note, setNote] = useState(item.own.find((r) => r.note)?.note ?? '')
  const [tried, setTried] = useState(false)
  const [keysOn, setKeysOn] = useNumberKeys()
  const save = useSave(item, who)
  const { questions } = item
  useEffect(() => {
    if (!keysOn) return
    const onKey = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey || event.repeat || isTyping(event.target)) return
      const at = Number(event.key) - 1
      const question = questions[Math.floor(at / CHOICES.length)]
      if (!/^[1-9]$/.test(event.key) || !question) return
      event.preventDefault()
      const verdict = CHOICES[at % CHOICES.length]!
      setAnswers((now) => ({ ...now, [question]: verdict }))
      document.getElementById(`${question}-${verdict}`)?.focus() // so Enter saves
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [keysOn, questions])
  const submit = (event: FormEvent) => {
    event.preventDefault()
    setTried(true)
    if (save.isPending || questions.some((q) => !answers[q])) return
    save.mutate({ answers, note: note.trim(), final: false }, { onSuccess: onSaved })
  }
  return (
    <form className="rating" aria-label="Your rating" onSubmit={submit} noValidate>
      {questions.map((q, i) => (
        <QuestionChoice key={q} question={q} hint={hintFor(q, item)} name={q} value={answers[q]} firstKey={keysOn ? i * CHOICES.length + 1 : undefined}
          error={tried && !answers[q] ? 'Choose an answer.' : undefined} onChange={(v) => setAnswers({ ...answers, [q]: v })} />
      ))}
      <Field label="Note (optional)">
        {(p) => <textarea {...p} rows={2} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />}
      </Field>
      {save.isError && <ErrorNotice error={save.error} />}
      <div className="actions">
        {back && <Link className="button" to={back}>Back</Link>}
        <button type="submit" className="primary" disabled={save.isPending}>Save and next</button>
      </div>
      <label className="check quiet small keys">
        <input type="checkbox" checked={keysOn} onChange={(e) => setKeysOn(e.target.checked)} />
        <span>Choose with the number keys, save with Enter</span>
      </label>
    </form>
  )
}

function WhatOthersSaid({ item }: { item: Item }) {
  if (!item.others?.length) return null
  const ratings = [...item.own, ...item.others]
  const people = [...new Set(ratings.map((r) => r.reviewer))]
  return (
    <Part title="What the reviewers said">
      <TableBox label="Ratings">
        <table>
          <thead><tr><th>Reviewer</th>{item.questions.map((q) => <th key={q}>{QUESTIONS[q].name}</th>)}<th>Note</th></tr></thead>
          <tbody>
            {people.map((who) => {
              const said = ratings.filter((r) => r.reviewer === who)
              const notes = [...new Set(said.map((r) => r.note).filter(Boolean))]
              return (
                <tr key={who}>
                  <th scope="row">{who}</th>
                  {item.questions.map((q) => {
                    const verdict = said.find((r) => r.question === q)?.verdict
                    return <td key={q}>{verdict ? VERDICTS[verdict] : 'Not rated'}</td>
                  })}
                  <td>{notes.map((n) => <PlainText key={n} text={n} />)}</td>
                </tr>
              )
            })}
            {item.final?.map((f) => (
              <tr key={f.question}>
                <th scope="row">{`Final decision by ${f.reviewer}`}</th>
                {item.questions.map((q) => <td key={q}>{q === f.question ? <strong>{VERDICTS[f.verdict]}</strong> : ''}</td>)}
                <td><PlainText text={f.note} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableBox>
    </Part>
  )
}

/** Decides the open questions or, if `earlier` holds decisions, corrects those. */
function Decision({ item, who, open, earlier = [], onSaved }: { item: Item; who: string; open: Question[]; earlier?: Schema<'RatingOut'>[]; onSaved?: () => void }) {
  const [answers, setAnswers] = useState<Answers>(() => Object.fromEntries(earlier.map((f) => [f.question, f.verdict])))
  const [reason, setReason] = useState(earlier[0]?.note ?? '')
  const [tried, setTried] = useState(false)
  const save = useSave(item, who)
  const submit = (event: FormEvent) => {
    event.preventDefault()
    setTried(true)
    if (save.isPending || !reason.trim() || open.some((q) => !answers[q])) return
    save.mutate({ answers, note: reason.trim(), final: true }, { onSuccess: onSaved })
  }
  return (
    <Part title="Final decision" anchor="decision">
      <p>The reviewers disagree. The decision counts from now on, and every rating is kept.</p>
      <form className="rating" onSubmit={submit} noValidate>
        {open.map((q) => (
          <QuestionChoice key={q} question={q} hint={hintFor(q, item)} name={`final-${q}`} value={answers[q]} choices={['pass', 'fail']}
            error={tried && !answers[q] ? 'Choose an answer.' : undefined} onChange={(v) => setAnswers({ ...answers, [q]: v })} />
        ))}
        <Field label="Reason" error={tried && !reason.trim() ? 'Give the reason.' : undefined}>
          {(p) => <textarea {...p} rows={2} maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} />}
        </Field>
        {save.isError && <ErrorNotice error={save.error} />}
        <div className="actions"><button type="submit" disabled={save.isPending}>Save decision</button></div>
      </form>
    </Part>
  )
}

function ChangeDecision({ item, who, earlier }: { item: Item; who: string; earlier: Schema<'RatingOut'>[] }) {
  const [changing, setChanging] = useState(false)
  return (
    <>
      <div className="actions"><button type="button" onClick={() => setChanging(!changing)}>{changing ? 'Keep decision' : 'Change decision'}</button></div>
      {changing && <Decision item={item} who={who} open={earlier.map((f) => f.question)} earlier={earlier} onSaved={() => setChanging(false)} />}
    </>
  )
}

function ToRate({ item }: { item: Item }) {
  const answer = item.output?.trim() ? <PlainText text={item.output} /> : <p>{item.output === null ? 'The app returned no answer.' : 'The app returned an empty answer.'}</p>
  return (
    <div className="to-rate">
      <Part title="Question"><PlainText text={item.input} /></Part>
      <Part title="Expected answer">
        {item.expected_output == null ? <p>This case has no expected answer.</p> : <PlainText text={item.expected_output} />}
      </Part>
      <Part title="Answer to rate"><div className="answer">{answer}</div></Part>
      <Part title="Documents the app found">
        {item.retrieved.length ? <Documents docs={item.retrieved} /> : <p>The app found no documents.</p>}
      </Part>
      <Part title="Tool calls the app made">
        {item.tool_calls.length ? <Calls calls={item.tool_calls} made /> : <p>The app called no tools.</p>}
      </Part>
      {item.reference_context.length > 0 && (
        <details open={!item.retrieved.length}>
          <summary>Documents that hold the right answer</summary>
          <Documents docs={item.reference_context} />
        </details>
      )}
    </div>
  )
}

export function ReviewItemPage() {
  const { setId = '', itemId } = useParams()
  const { project, canWrite } = useProject()
  const [search] = useSearchParams()
  const navigate = useNavigate()
  const moved = (useLocation().state as { moved?: boolean } | null)?.moved
  const who = search.get('as') ?? ''
  const list = useGet(ITEMS, { path: { set_id: setId }, query: { reviewer: who } }, { enabled: who !== '' })
  const loaded = useGet(ITEM, { path: { item_id: itemId ?? '' }, query: { reviewer: who } }, { enabled: who !== '' && itemId !== undefined })
  const heading = useRef<HTMLDivElement>(null)
  const item = loaded.data
  const ready = item !== undefined
  useEffect(() => {
    if (moved && ready) heading.current?.focus() // the button that had the focus is gone
  }, [moved, ready, itemId])

  const review = `/p/${project.id}/reviews/${setId}`
  const as = `?as=${encodeURIComponent(who)}`
  const to = (id: string) => `${review}/rate/${id}${as}`
  if (!who) return <Navigate replace to={review} />
  if (isMissing(list.error) || isMissing(loaded.error) || (item && item.set_id !== setId)) return <Missing what="Answer" />
  const problem = list.error ?? loaded.error
  if (problem) return <ErrorNotice error={problem} onRetry={() => { void list.refetch(); if (itemId) void loaded.refetch() }} />
  const rows = list.data
  if (rows && !itemId) {
    const first = rows.find((r) => !r.rated)
    return <Navigate replace to={first ? to(first.id) : review + as} />
  }
  if (!rows || !item) return <Loading what="the answer" />

  const at = rows.findIndex((r) => r.id === item.id)
  const previous = rows[at - 1]
  const following = rows[at + 1]
  const open = canWrite && !item.finished
  const undecided = open && item.needs_decision?.length ? item.needs_decision : null
  const decided = open && !undecided && item.final?.length ? item.final : null
  const next = () => {
    const unrated = rows.filter((r) => !r.rated && r.id !== item.id)
    const target = unrated.find((r) => r.position > item.position) ?? unrated[0]
    void navigate(target ? to(target.id) : review + as, { state: { moved: true } })
  }
  return (
    <>
      <p><Link to={review + as}>{`Back to ${item.set_name}`}</Link></p>
      <div ref={heading} tabIndex={-1} className="moved-to">
        <PageHeading title={`Answer ${item.position} of ${item.total}`}>
          <span>{`Reviewer: ${who}`}</span>
          <span className="quiet">{`${rate(rows.filter((r) => r.rated).length, rows.length)} rated`}</span>
        </PageHeading>
      </div>
      {undecided && <p className="notice">The reviewers disagree about this answer. <a href="#decision">Go to the final decision</a></p>}
      <div className="rate">
        <ToRate item={item} />
        {open ? <RatingForm key={item.id} item={item} who={who} back={previous ? to(previous.id) : null} onSaved={next} /> : (
          <div className="rating">
            <p>{item.finished ? 'This review is finished, so its ratings can no longer change.' : project.archived_at ? 'This project is archived, so its answers cannot be rated.' : 'Your key can only read, so it cannot rate answers.'}</p>
            <div className="actions">
              {previous && <Link className="button" to={to(previous.id)}>Back</Link>}
              {following && <Link className="button" to={to(following.id)}>Next</Link>}
            </div>
          </div>
        )}
      </div>
      <WhatOthersSaid item={item} />
      {undecided && <Decision key={`final-${item.id}`} item={item} who={who} open={undecided} />}
      {decided && <ChangeDecision key={`change-${item.id}`} item={item} who={who} earlier={decided} />}
    </>
  )
}
