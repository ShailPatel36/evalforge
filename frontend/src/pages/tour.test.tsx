import { screen, within } from '@testing-library/react'
import meta from '../../demo-data/meta.json'
import { recordedFetch } from '../api/recorded'
import { open } from '../test/render'

const { tour } = meta
const summaryOf = async (run: string, project = tour.project) =>
  (await (await recordedFetch(`/runs/${run}`, { headers: { 'X-Project-Id': project } })).json()).summary

beforeEach(() => {
  vi.stubEnv('MODE', 'demo')
  vi.stubGlobal('fetch', recordedFetch)
})
afterEach(() => vi.unstubAllEnvs())

it('tells the story in three steps, with numbers from the saved runs', async () => {
  open('/')
  expect(await screen.findByRole('heading', { level: 1 })).toHaveTextContent('EvalForge tests AI apps before release')
  const steps = within(await screen.findByRole('list', { name: 'The story in three steps' })).getAllByRole('listitem')
  expect(steps).toHaveLength(3)
  const [good, weak] = [await summaryOf(tour.good), await summaryOf(tour.weak)]
  const right = (s: typeof good) => s.evaluators.judge_correctness.passed
  expect(steps[0]).toHaveTextContent(`from ${right(good)} of 100 to ${right(weak)} of 100`)
  const search = weak.evaluators.retrieval_recall
  expect(steps[1]).toHaveTextContent(`in ${search.failed} of ${search.passed + search.failed}`)
  expect(within(steps[0]!).getByRole('link')).toHaveAttribute('href', `/p/${tour.project}/compare?baseline=${tour.good}&candidate=${tour.weak}`)
  expect(within(steps[2]!).getAllByRole('link')).toHaveLength(2)
  expect(screen.getByRole('link', { name: 'The code on GitHub' })).toHaveAttribute('href', 'https://github.com/ShailPatel36/evalforge')
})

it('says what is simulated, and what the real sample does not show', async () => {
  open('/')
  const label = await screen.findByText(/answers and the judge in this story are simulated/)
  const story = screen.getByRole('list', { name: 'The story in three steps' })
  expect(label.compareDocumentPosition(story)).toBe(Node.DOCUMENT_POSITION_FOLLOWING) // before the first number
  const real = await summaryOf(tour.real.good, tour.real.project)
  const { passed, failed } = real.evaluators.judge_correctness
  expect(await screen.findByText(new RegExp(`Good version: ${passed} of ${passed + failed} answers correct`))).toBeVisible()
  expect(screen.getByText(/not yet been reliably checked against people/)).toBeVisible()
})

it('every page says that it is a saved copy, and offers no way to sign out or change anything', async () => {
  const { user, router } = open('/')
  expect(await screen.findByText(/^Saved demo from .*Nothing can be changed\.$/)).toBeVisible()
  await user.click(await screen.findByRole('link', { name: 'See what got worse' }))
  expect(await screen.findByRole('heading', { name: 'Compare runs' })).toBeVisible()
  expect(screen.getByText(/^Saved demo from/)).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Sign out' })).toBeNull()
  expect(screen.queryByRole('link', { name: 'Settings' })).toBeNull()
  expect(screen.queryByRole('link', { name: 'Reviews' })).toBeNull()
  await router.navigate(`/p/${tour.real.project}/runs`)
  expect(await screen.findAllByText('support-assistant-gemini v1')).not.toHaveLength(0)
  await router.navigate('/p/none/runs')
  expect(await screen.findByText(/may not be in the saved demo/)).toBeVisible()
})

it('offers no download where no report was saved', async () => {
  const { router } = open(`/p/${tour.project}/runs/${tour.weak}`)
  expect(await screen.findByText('Export')).toBeVisible()
  await router.navigate(`/p/${tour.real.project}/runs/${tour.real.good}`)
  expect(await screen.findByRole('heading', { name: /support-assistant-gemini/ })).toBeVisible()
  expect(screen.queryByText('Export')).toBeNull()
})

it('typed addresses of forms and reviews say what the demo leaves out', async () => {
  const { router } = open(`/p/${tour.project}/runs/new`)
  expect(await screen.findByText('Nothing can be changed here, because this is a saved demo.')).toBeVisible()
  await router.navigate(`/p/${tour.project}/reviews`)
  expect(await screen.findByRole('heading', { name: 'Reviews are not in the saved demo' })).toBeVisible()
})
