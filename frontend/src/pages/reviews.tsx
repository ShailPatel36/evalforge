import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import type { Schema } from '../api/client'
import { useApi, useGet, useGetPages, useProject } from '../api/queries'
import { itemName, useRunList } from '../components/RunPicker'
import { StatusLabel } from '../components/labels'
import { Dialog, EmptyState, ErrorNotice, Field, Loading, Missing, PageHeading, Part, ShowMore, TableBox, fieldError, isMissing } from '../components/ui'
import { count, rate, when } from '../lib/format'
import { QUESTIONS, WHICH, type Question, type Which } from '../lib/names'
import { toNumber } from '../lib/numbers'
import { NotAllowed } from './not-allowed'

const MOST_RUNS = 10

export function ReviewsPage() {
  const { project, canWrite } = useProject()
  const reviews = useGetPages('/review-sets', {})
  const base = `/p/${project.id}/reviews`
  return (
    <>
      <PageHeading title="Reviews">
        {canWrite && <Link className="button primary" to={`${base}/new`}>New review</Link>}
      </PageHeading>
      {reviews.isPending && <Loading what="reviews" />}
      {reviews.isError && <ErrorNotice error={reviews.error} onRetry={() => reviews.refetch()} />}
      {reviews.items?.length === 0 && (
        <EmptyState title={import.meta.env.MODE === 'demo' ? 'Reviews are not in the saved demo' : 'No reviews yet'}>
          <p>In a review, people rate answers without knowing which version wrote them. Their ratings show how far the automated judges can be trusted.</p>
        </EmptyState>
      )}
      {reviews.items && reviews.items.length > 0 && (
        <TableBox label="Reviews">
          <table>
            <thead><tr><th>Review</th><th className="number">Answers</th><th>Rated</th><th>Created</th><th>Finished</th></tr></thead>
            <tbody>
              {reviews.items.map((r) => (
                <tr key={r.id}>
                  <th scope="row"><Link to={`${base}/${r.id}`}>{r.name}</Link></th>
                  <td className="number">{count(r.items)}</td>
                  <td><Progress review={r} /></td>
                  <td>{when(r.created_at)}</td>
                  <td>{r.finished_at ? when(r.finished_at) : 'Not yet'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      )}
      <ShowMore list={reviews} />
    </>
  )
}

function Form() {
  const api = useApi()
  const { project } = useProject()
  const client = useQueryClient()
  const navigate = useNavigate()
  const runs = useRunList()
  const ended = runs.data?.items.filter((r) => r.status !== 'queued' && r.status !== 'running')
  const [name, setName] = useState('')
  const [people, setPeople] = useState('')
  const [asked, setAsked] = useState<Question[]>(['correctness', 'groundedness'])
  const [chosen, setChosen] = useState<string[]>([])
  const [which, setWhich] = useState<Which>('all')
  const [most, setMost] = useState('50')
  const [tried, setTried] = useState(false)
  const create = useMutation({
    mutationFn: (body: Schema<'ReviewSetIn'>) => api.post('/review-sets', { body }),
    onSuccess: (made) => {
      void client.invalidateQueries({ queryKey: [project.id, '/review-sets'] })
      void navigate(`/p/${project.id}/reviews/${made.id}`)
    },
  })
  const reviewers = people.split('\n').map((p) => p.trim()).filter(Boolean)
  const limit = toNumber(most)
  const wrong = {
    name: name.trim() ? undefined : 'Enter a name.',
    people: reviewers.length ? undefined : 'Enter at least one name.',
    asked: asked.length ? undefined : 'Choose at least one question.',
    runs: !chosen.length ? 'Choose at least one run.' : chosen.length > MOST_RUNS ? `Choose up to ${MOST_RUNS} runs.` : undefined,
    most: Number.isInteger(limit) && limit >= 1 && limit <= 200 ? undefined : 'Enter a whole number from 1 to 200.',
  }
  const shown = (key: keyof typeof wrong) => (tried ? wrong[key] : undefined)
  const toggle = <T,>(list: T[], item: T) => (list.includes(item) ? list.filter((x) => x !== item) : [...list, item])
  const submit = (event: FormEvent) => {
    event.preventDefault()
    setTried(true)
    if (create.isPending || Object.values(wrong).some(Boolean)) return
    create.mutate({ name: name.trim(), questions: asked, reviewers, run_ids: chosen, select: which, limit })
  }
  return (
    <form className="page-form" onSubmit={submit} noValidate>
      <Field label="Name" error={shown('name') ?? fieldError(create.error, 'name')}>
        {(p) => <input {...p} maxLength={100} autoComplete="off" value={name} onChange={(e) => setName(e.target.value)} />}
      </Field>
      <Field label="Reviewers" hint="One name on each line. Reviewers see each other's ratings of an answer only after their own." error={shown('people')}>
        {(p) => <textarea {...p} rows={3} value={people} onChange={(e) => setPeople(e.target.value)} />}
      </Field>
      <fieldset className="choices" aria-describedby={shown('asked') && 'asked-error'}>
        <legend>Questions</legend>
        {(Object.keys(QUESTIONS) as Question[]).map((q) => (
          <label key={q} className="check">
            <input type="checkbox" checked={asked.includes(q)} onChange={() => setAsked(toggle(asked, q))} />
            <span>{QUESTIONS[q].ask}</span>
          </label>
        ))}
        {shown('asked') && <p className="field-error" id="asked-error">{wrong.asked}</p>}
      </fieldset>
      <fieldset className="choices" aria-describedby={shown('runs') && 'runs-error'}>
        <legend>Runs to take answers from</legend>
        <p className="hint">Answers from all chosen runs are mixed. The same answer from two runs is rated once.</p>
        {runs.isPending && <Loading what="runs" />}
        {runs.isError && <ErrorNotice error={runs.error} onRetry={() => runs.refetch()} />}
        {ended?.length === 0 && <p>No run has finished yet.</p>}
        {ended && ended.length > 0 && (
          <div className="run-choices">
            {ended.map((r) => (
              <label key={r.id} className="check">
                <input type="checkbox" checked={chosen.includes(r.id)} onChange={() => setChosen(toggle(chosen, r.id))} />
                <span>{itemName(r)} <span className="quiet">{`on ${r.dataset.name} v${r.dataset.version}`}</span></span>
              </label>
            ))}
          </div>
        )}
        {shown('runs') && <p className="field-error" id="runs-error">{wrong.runs}</p>}
      </fieldset>
      <Field label="Which answers">
        {(p) => (
          <select {...p} value={which} onChange={(e) => setWhich(e.target.value as Which)}>
            {Object.entries(WHICH).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
          </select>
        )}
      </Field>
      <Field label="Most answers" hint="If there are more, a mixed selection is taken." error={shown('most')}>
        {(p) => <input {...p} inputMode="numeric" autoComplete="off" value={most} onChange={(e) => setMost(e.target.value)} />}
      </Field>
      {create.isError && <ErrorNotice error={create.error} />}
      <div className="actions">
        <button type="submit" className="primary" disabled={create.isPending}>Create review</button>
        <Link className="button" to={`/p/${project.id}/reviews`}>Cancel</Link>
      </div>
    </form>
  )
}

export function ReviewFormPage() {
  const { canWrite } = useProject()
  if (!canWrite) return <NotAllowed title="New review" />
  return <><PageHeading title="New review" /><Form /></>
}

function Answers({ setId, who }: { setId: string; who: string }) {
  const { project } = useProject()
  const items = useGet('/review-sets/{set_id}/items', { path: { set_id: setId }, query: { reviewer: who } })
  const done = items.data?.every((i) => i.rated)
  return (
    <Part title={`Answers for ${who}`}>
      {items.isPending && <Loading what="the answers" />}
      {items.isError && <ErrorNotice error={items.error} onRetry={() => items.refetch()} />}
      {done && <p className="notice" role="status">{`Every answer is rated. Thank you, ${who}.`}</p>}
      {items.data && (
        <TableBox label={`Answers for ${who}`}>
          <table>
            <thead><tr><th className="number">Answer</th><th>Question</th><th>State</th></tr></thead>
            <tbody>
              {items.data.map((i) => (
                <tr key={i.id}>
                  <td className="number">{i.position}</td>
                  <th scope="row" className="case-input"><Link to={`/p/${project.id}/reviews/${setId}/rate/${i.id}?as=${encodeURIComponent(who)}`}>{i.input}</Link></th>
                  <td><StatusLabel status={i.needs_decision?.length ? 'disagree' : i.rated ? 'rated' : 'unrated'} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      )}
    </Part>
  )
}

export function Progress({ review }: { review: Pick<Schema<'ReviewSetOut'>, 'reviewers' | 'progress' | 'items'> }) {
  return <ul className="lines">{review.reviewers.map((who) => <li key={who}>{`${who}: ${rate(review.progress[who], review.items)}`}</li>)}</ul>
}

function Finish({ review, onClose }: { review: Schema<'ReviewSetOut'>; onClose: () => void }) {
  const api = useApi()
  const client = useQueryClient()
  const { project } = useProject()
  const finish = useMutation({
    mutationFn: () => api.post('/review-sets/{set_id}/finish', { path: { set_id: review.id } }),
    onSuccess: () => {
      onClose()
      for (const path of ['/review-sets', '/review-sets/{set_id}', '/review-sets/{set_id}/agreement', '/review-sets/{set_id}/items', '/review-items/{item_id}'])
        void client.invalidateQueries({ queryKey: [project.id, path] })
    },
  })
  return (
    <Dialog title="Finish this review?" onClose={onClose}>
      <p>No rating can be added or changed after this. The comparison with the judges then opens. Answers that a reviewer has not rated are left out of it.</p>
      <p>Rated so far:</p>
      <Progress review={review} />
      {finish.isError && <ErrorNotice error={finish.error} />}
      <div className="actions">
        <button type="button" className="primary" disabled={finish.isPending} onClick={() => finish.mutate()}>Finish review</button>
        <button type="button" onClick={onClose}>Cancel</button>
      </div>
    </Dialog>
  )
}

export function ReviewSetPage() {
  const { setId = '' } = useParams()
  const { project, canWrite } = useProject()
  const [search] = useSearchParams()
  const [finishing, setFinishing] = useState(false)
  const review = useGet('/review-sets/{set_id}', { path: { set_id: setId } })
  if (isMissing(review.error)) return <Missing what="Review" />
  if (review.error) return <ErrorNotice error={review.error} onRetry={() => review.refetch()} />
  if (!review.data) return <Loading what="the review" />
  const { name, items, reviewers, progress, questions, select, finished_at } = review.data
  const base = `/p/${project.id}/reviews`
  const who = search.get('as')
  return (
    <>
      <p><Link to={base}>Back to reviews</Link></p>
      <PageHeading title={name} />
      <p>The rating page does not say which version wrote an answer or how it was scored, so that each rating is the reviewer's own.</p>
      <Part title="Reviewers">
        <TableBox label="Reviewers">
          <table>
            <thead><tr><th>Reviewer</th><th className="number">Rated</th><th><span className="unseen">Actions</span></th></tr></thead>
            <tbody>
              {reviewers.map((r) => {
                const as = `?as=${encodeURIComponent(r)}`
                const rated = progress[r] ?? 0
                return (
                  <tr key={r}>
                    <th scope="row">{r}</th>
                    <td className="number">{rate(rated, items)}</td>
                    <td>
                      <div className="actions">
                        {canWrite && !finished_at && rated < items && <Link to={`${base}/${setId}/rate${as}`}>{`${rated ? 'Continue' : 'Start'} as ${r}`}</Link>}
                        <Link to={as}>{`List answers for ${r}`}</Link>
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </TableBox>
        {finished_at
          ? <p>{`This review was finished on ${when(finished_at)}. Its ratings can no longer change.`}</p>
          : canWrite && <div className="actions"><button type="button" onClick={() => setFinishing(true)}>Finish review</button></div>}
        <p><Link to={`${base}/${setId}/agreement`}>Compare the judges with the reviewers</Link></p>
        <p className="quiet">{`Which answers: ${select ? WHICH[select] : 'not stored for this review'}`}</p>
        <p className="quiet">{`Each answer is rated on: ${questions.map((q) => QUESTIONS[q].ask).join(' ')}`}</p>
      </Part>
      {finishing && <Finish review={review.data} onClose={() => setFinishing(false)} />}
      {who && <Answers key={who} setId={setId} who={who} />}
    </>
  )
}
