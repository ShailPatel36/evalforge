import { Link, useParams } from 'react-router'
import type { Schema } from '../api/client'
import { useGet, useProject } from '../api/queries'
import { SimulatedLabel } from '../components/labels'
import { PlainText } from '../components/PlainText'
import { ErrorNotice, Loading, Missing, PageHeading, Part, TableBox, isMissing } from '../components/ui'
import { count, percent, rate, score } from '../lib/format'
import { QUESTIONS, VERDICTS } from '../lib/names'
import { Progress } from './reviews'

type Judge = Schema<'JudgeAgreement'>

const between = (low: number | null, high: number | null, show: (x: number) => string) =>
  low !== null && high !== null && <p className="quiet small">{`${show(low)} to ${show(high)}`}</p>

const leftOut = (j: Judge) => ([
  [j.unrated, 'not rated by every reviewer'],
  [j.undecided, 'without a final decision'],
  [j.unsure, 'where the reviewers cannot tell'],
  [j.judge_error, 'with an evaluation error'],
  [j.not_judged, 'not scored by this judge'],
] as const).filter(([n]) => n > 0)

function Judges({ judges, label }: { judges: Judge[]; label: string }) {
  return (
    <TableBox label={label}>
      <table aria-label={label}>
        <thead>
          <tr>
            <th>Judge</th><th className="number">Same verdict</th><th className="number">Cohen's kappa</th>
            <th className="number">Only the judge says yes</th><th className="number">Only the people say yes</th><th>Answers left out</th>
          </tr>
        </thead>
        <tbody>
          {judges.map((j) => {
            const done = j.status === 'done'
            return (
              <tr key={j.evaluator_version_id}>
                <th scope="row">{j.judge_model}{j.simulated && <> <SimulatedLabel /></>}</th>
                <td className="number">
                  {done ? `${rate(j.agree, j.n)} (${percent(j.rate)})` : 'Not done'}
                  {between(j.rate_low, j.rate_high, percent)}
                </td>
                <td className="number">
                  {done ? score(j.kappa) : 'Not done'}
                  {between(j.kappa_low, j.kappa_high, score)}
                  {j.note && <p className="quiet small">{j.note}</p>}
                </td>
                <td className="number">{done ? count(j.only_judge_passes) : 'Not done'}</td>
                <td className="number">{done ? count(j.only_person_passes) : 'Not done'}</td>
                <td>
                  {leftOut(j).length ? <ul className="lines">{leftOut(j).map(([n, why]) => <li key={why}>{`${count(n)} ${why}`}</li>)}</ul> : 'None'}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </TableBox>
  )
}

function Differences({ judge, named }: { judge: Judge; named: boolean }) {
  const { project } = useProject()
  if (judge.status !== 'done') return null
  const label = named ? `Where ${judge.judge_model} and the people differ` : 'Where the judge and the people differ'
  return (
    <>
      <h3>{label}</h3>
      {judge.differences.length === 0 ? <p>The judge and the people agree on every answer compared so far.</p> : (
        <TableBox label={label}>
          <table>
            <thead><tr><th className="number">Answer</th><th>Question</th><th>Judge</th><th>People</th><th>The judge's reason</th></tr></thead>
            <tbody>
              {judge.differences.map((d) => (
                <tr key={d.item_id}>
                  <td className="number">{d.position}</td>
                  <th scope="row" className="case-input"><Link to={`/p/${project.id}/runs/${d.run_id}/cases/${d.run_case_id}`}>{d.input}</Link></th>
                  <td>{VERDICTS[d.judge]}</td>
                  <td>{VERDICTS[d.person]}</td>
                  <td className="reason roomy"><PlainText text={d.judge_reason} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      )}
    </>
  )
}

/** Why the numbers of this review do not describe the judge on usual answers. */
const NOT_TYPICAL = {
  failed: 'These answers were picked because they failed a check',
  disputed: 'These answers were picked because they were unclear',
  unknown: 'How these answers were picked was not stored',
}

export function AgreementPage() {
  const { setId = '' } = useParams()
  const { project } = useProject()
  const loaded = useGet('/review-sets/{set_id}/agreement', { path: { set_id: setId } })
  if (isMissing(loaded.error)) return <Missing what="Review" />
  if (loaded.error) return <ErrorNotice error={loaded.error} onRetry={() => loaded.refetch()} />
  if (!loaded.data) return <Loading what="the comparison" />
  const { set_name, questions, select, finished_at } = loaded.data
  return (
    <>
      <p><Link to={`/p/${project.id}/reviews/${setId}`}>{`Back to ${set_name}`}</Link></p>
      <PageHeading title="Judges and reviewers" />
      {select !== 'all' && <p className="notice">{`${NOT_TYPICAL[select ?? 'unknown']}, so a judge may do better or worse on others. Reports do not use this review.`}</p>}
      {!finished_at && (
        <Part title="Not finished yet">
          <p>The judges stay hidden until this review is finished, so that no rating can be changed to fit them. Rated so far:</p>
          <Progress review={loaded.data} />
        </Part>
      )}
      {finished_at && <p>An answer counts here once every reviewer has rated it. Kappa takes away the agreement that chance alone would give: 1 is full agreement, and 0 is no better than chance. The smaller numbers are 95% intervals.</p>}
      {questions.map(({ question, judges }) => {
        const { ask } = QUESTIONS[question]
        return (
          <Part key={question} title={ask}>
            {judges.length === 0 ? <p>No judge has scored these answers for this question.</p> : <Judges judges={judges} label={`Judges: ${ask}`} />}
            {judges.map((j) => <Differences key={j.evaluator_version_id} judge={j} named={judges.length > 1} />)}
          </Part>
        )
      })}
    </>
  )
}
