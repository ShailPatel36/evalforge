import type { ReactNode } from 'react'
import { Link } from 'react-router'
import meta from '../../demo-data/meta.json'
import { useGet } from '../api/queries'
import type { Run } from '../api/runs'
import { SimulatedLabel } from '../components/labels'
import { ErrorNotice, Loading, Part } from '../components/ui'
import { rate } from '../lib/format'

const useSaved = (id: string) => useGet('/runs/{run_id}', { path: { run_id: id } })

/** "99 of 100", for one check of one run. */
function result(run: Run, check: string, of: 'passed' | 'failed' = 'passed') {
  const m = run.summary.evaluators[check]
  return rate(m?.[of], m && m.passed + m.failed)
}

const Step = ({ title, children, links }: { title: string; children: ReactNode; links: [to: string, text: string][] }) => (
  <li>
    <h2>{title}</h2>
    <p>{children}</p>
    <p className="step-links">{links.map(([to, text]) => <Link key={to} className="button" to={to}>{text}</Link>)}</p>
  </li>
)

function RealSample({ sample }: { sample: { project: string; good: string; weak: string } }) {
  const [good, weak] = [useSaved(sample.good).data, useSaved(sample.weak).data]
  if (!good || !weak) return null
  const sentence = (run: Run) => `${result(run, 'judge_correctness')} answers correct and ${result(run, 'judge_groundedness')} fully supported`
  return (
    <Part title="A small sample with the real Gemini">
      <p>{`Gemini also wrote and judged real answers to ${good.summary.cases_total} questions, once per version. Good version: ${sentence(good)}. Weak version: ${sentence(weak)}.`}</p>
      <p>So few questions show that the parts work together, not how good a model is. Gemini as a judge has not yet been reliably checked against people.</p>
      <p><Link to={`/p/${sample.project}/compare?baseline=${sample.good}&candidate=${sample.weak}`}>Compare the two Gemini versions</Link></p>
    </Part>
  )
}

/** The first page of the public demo. Every number on it is read from the saved runs. */
export function TourPage() {
  const { tour } = meta // read here, not above, so that the normal build can leave the file out
  const project = `/p/${tour.project}`
  const runs = [useSaved(tour.good), useSaved(tour.weak), useSaved(tour.fixed)]
  const [good, weak, fixed] = runs.map((r) => r.data)
  const failed = runs.find((r) => r.error)?.error
  if (!good || !weak || !fixed) return failed ? <ErrorNotice error={failed} /> : <Loading what="the demo" />
  const page = (run: Run) => `${project}/runs/${run.id}`
  return (
    <div className="tour">
      <title>EvalForge demo</title>
      <h1>EvalForge tests AI apps before release and blocks the bad ones.</h1>
      <p className="lead">A shop's support assistant got a new version. Nobody has checked its answers yet. Is it safe to release?</p>
      <div className="notice">
        <SimulatedLabel />
        <p>The answers and the judge in this story are simulated, so anyone can run it without a key. The search, the scoring, the statistics and the release gate are real code.</p>
      </div>
      <ol className="steps" aria-label="The story in three steps">
        <Step title="The answers got worse" links={[[`${project}/compare?baseline=${good.id}&candidate=${weak.id}`, 'See what got worse']]}>
          {`On the same questions, correct answers fell from ${result(good, 'judge_correctness')} to ${result(weak, 'judge_correctness')}.`}
        </Step>
        <Step title="The main cause is the search" links={[[`${page(weak)}?cause=retrieval_miss#cases`, 'See the failed cases']]}>
          {`The new version did not find the right help article in ${result(weak, 'retrieval_recall', 'failed')} questions that need one. Open a case to see the wrong article and what the app then claimed.`}
        </Step>
        <Step title="The release is blocked" links={[[`${page(weak)}#gate`, 'See it blocked'], [`${page(fixed)}#gate`, 'See the repaired version pass']]}>
          {`A release policy sets the limits. The weak version breaks them. The repaired version, with ${result(fixed, 'judge_correctness')} correct, passes.`}
        </Step>
      </ol>
      <Part title="More to look at">
        <ul>
          <li><Link to={`${project}/compare?baseline=${tour.agent.good}&candidate=${tour.agent.weak}`}>An agent that works in several steps</Link>, and the step where each failure happened</li>
          <li><Link to={`${project}/traces`}>Traces</Link>, with every step the app took for an answer</li>
          <li><Link to={`${project}/datasets`}>The test questions</Link>, all made up for this demo</li>
          <li><a href="https://github.com/ShailPatel36/evalforge">The code on GitHub</a>, with how it is built and how to run it</li>
        </ul>
      </Part>
      {tour.real && <RealSample sample={tour.real} />}
    </div>
  )
}
