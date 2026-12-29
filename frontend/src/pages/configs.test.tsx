import { screen, waitFor, within } from '@testing-library/react'
import { EVALUATORS, KEY_SESSION, page, versioned } from '../test/data'
import { fakeApi, open, problem } from '../test/render'

const BODY = {
  name: 'support-assistant', adapter: { type: 'python', target: 'demo.app:answer' }, model: 'mock', prompt_version: 'v1', prompt_text: 'Be kind.',
  retrieval: { articles: 3 }, tools: ['lookup_order'], evaluators: [{ name: 'judge_correctness', params: {} }], seed: null,
}
const config = versioned('c1', 'support-assistant', 1, BODY)
const setup = (session: unknown = KEY_SESSION) =>
  fakeApi({ 'GET /session': session, 'GET /configs': page(config), 'GET /configs/c1': config, 'GET /evaluators': EVALUATORS })
const save = () => screen.getByRole('button', { name: 'Save configuration' })
const NEW = '/p/p1/configs/new'

test('the list shows what each version tested', async () => {
  setup()
  const { user } = open('/p/p1/configs')
  const row = (await screen.findByRole('rowheader', { name: /support-assistant v1/ })).closest('tr')!
  await user.click(within(row).getByText('Details'))
  expect(row).toHaveTextContent('demo.app:answer')
  expect(row).toHaveTextContent('Be kind.')
  expect(row).toHaveTextContent('Correctness')
  expect(within(row).getByRole('link', { name: 'New version of support-assistant' })).toHaveAttribute('href', `${NEW}?from=c1`)
  expect(within(row).getByRole('link', { name: 'Start a run with support-assistant v1' })).toHaveAttribute('href', '/p/p1/runs/new?config=c1')
})

test('a read-only key sees no way to change anything', async () => {
  setup({ ...KEY_SESSION, scopes: ['read'] })
  const { unmount } = open('/p/p1/configs')
  await screen.findByRole('rowheader', { name: /support-assistant v1/ })
  expect(screen.queryByRole('link', { name: /New|Start/ })).toBeNull()
  unmount()
  open(NEW)
  expect(await screen.findByText(/Nothing can be changed here/)).toBeVisible()
})

const fill = async (user: ReturnType<typeof open>['user'], ...evaluators: string[]) => {
  await user.type(await screen.findByLabelText('Name'), 'mine')
  await user.type(screen.getByLabelText('Model'), 'm')
  for (const name of evaluators) await user.click(screen.getByLabelText(new RegExp(`^${name}`)))
}

test('evaluators come from the API and their settings are checked before sending', async () => {
  const api = setup()
  const { user } = open(NEW)
  await fill(user)
  await user.click(save())
  expect(screen.getByText('Choose at least one evaluator.')).toBeVisible()
  await user.click(screen.getByLabelText(/^Regular expression/))
  await user.click(screen.getByLabelText(/^Correctness/))
  await user.click(screen.getByLabelText(/^JSON schema/))
  await user.type(screen.getByLabelText('Pass mark'), '7')
  expect(screen.getByLabelText('Pattern')).toHaveAccessibleDescription(/needed/)
  expect(screen.getByLabelText('Pass mark')).toHaveAccessibleDescription(/from 0 to 1/)
  expect(screen.getByLabelText('Schema')).toHaveAccessibleDescription(/needed/)
  await user.click(save())
  expect(api.count('POST /configs')).toBe(0)
})

test('the chosen evaluators are sent with only the settings that were filled in', async () => {
  const api = setup()
  api.set('POST /configs', config)
  const { user, at } = open(NEW)
  await fill(user, 'Regular expression', 'Correctness', 'Required terms', 'JSON schema')
  await user.type(screen.getByLabelText('Pattern'), '^yes')
  await user.type(screen.getByLabelText('Terms'), '30 days{enter}full refund')
  await user.type(screen.getByLabelText('Schema'), '{{"type": "object"}')
  await user.click(save())
  await waitFor(() => expect(at()).toBe('/p/p1/configs'))
  expect(api.last('POST /configs')?.body).toEqual({
    name: 'mine', adapter: { type: 'mock' }, model: 'm', prompt_version: '', prompt_text: '', retrieval: {}, tools: [], seed: null,
    evaluators: [
      { name: 'regex', params: { pattern: '^yes' } }, { name: 'judge_correctness', params: {} },
      { name: 'required_terms', params: { terms: ['30 days', 'full refund'] } }, { name: 'json_schema', params: { schema: { type: 'object' } } },
    ],
  })
})

test('optional numbers and yes-or-no settings are sent as numbers and true or false', async () => {
  const api = setup()
  api.set('POST /configs', config)
  const { user, at } = open(NEW)
  await fill(user, 'Retrieval recall', 'Citation validity')
  expect(screen.getByLabelText('Top k')).toHaveAccessibleDescription('How many documents count. All of them if left empty.')
  await user.type(screen.getByLabelText('Top k'), '2.5')
  await user.selectOptions(screen.getByLabelText('Required'), 'Yes')
  await user.click(save())
  expect(screen.getByLabelText('Top k')).toHaveAccessibleDescription(/whole number of at least 1/)
  await user.clear(screen.getByLabelText('Top k'))
  await user.type(screen.getByLabelText('Top k'), '3')
  await user.click(save())
  await waitFor(() => expect(at()).toBe('/p/p1/configs'))
  expect(api.last('POST /configs')?.body).toMatchObject({ evaluators: [
    { name: 'retrieval_recall', params: { k: 3 } }, { name: 'citation_validity', params: { required: true } },
  ] })
})

test('your own evaluators are marked as such', async () => {
  setup()
  open(NEW)
  expect(await screen.findByLabelText(/No promises The answer must not promise too much. Your own code on this server./)).toBeInTheDocument()
})

test('a list explains itself in the words of the API', async () => {
  setup()
  const { user } = open(NEW)
  await fill(user, 'Required terms')
  expect(screen.getByLabelText('Terms')).toHaveAccessibleDescription('Those named in a case are added. One on each line.')
})

test('a setting saved as null or false opens as it was', async () => {
  const api = setup()
  const old = { ...BODY, evaluators: [{ name: 'retrieval_recall', params: { k: null } }, { name: 'citation_validity', params: { required: false } }] }
  api.set('GET /configs/c1', versioned('c1', 'support-assistant', 1, old))
  open(`${NEW}?from=c1`)
  expect(await screen.findByLabelText('Top k')).toHaveValue('')
  expect(screen.getByLabelText('Required')).toHaveValue('false')
})

test("an evaluator's setting that the API refuses is shown beside it", async () => {
  const api = setup()
  api.set('POST /configs', problem(422, "Invalid settings for evaluator 'regex'", 'invalid_input', [{ field: 'pattern', message: 'not a valid pattern' }]))
  const { user } = open(NEW)
  await user.type(await screen.findByLabelText('Name'), 'mine')
  await user.type(screen.getByLabelText('Model'), 'm')
  await user.click(screen.getByRole('checkbox', { name: /^Regular expression/ }))
  await user.type(screen.getByLabelText('Pattern'), '(')
  await user.click(save())
  await waitFor(() => expect(screen.getByLabelText('Pattern')).toHaveAccessibleDescription(/not a valid pattern/))
})

test('a config that contains a secret is refused with the API message and the form keeps its values', async () => {
  const api = setup()
  const message = 'The config contains a secret. Name an environment variable in auth_env instead.'
  api.set('POST /configs', problem(422, message, 'invalid_input'))
  const { user, at } = open(NEW)
  await user.type(await screen.findByLabelText('Name'), 'mine')
  await user.selectOptions(screen.getByLabelText('How to reach the app'), 'rest')
  await user.type(screen.getByLabelText('Address'), 'http://app.test/answer')
  await user.type(screen.getByLabelText('Variable holding the credential'), 'APP_TOKEN')
  await user.type(screen.getByLabelText('Model'), 'm')
  await user.type(screen.getByLabelText('Prompt'), 'key is 123')
  await user.click(screen.getByRole('checkbox', { name: /^Correctness/ }))
  await user.click(save())
  expect(await screen.findByText(message)).toBeVisible()
  expect(screen.getByLabelText('Prompt')).toHaveValue('key is 123')
  expect(screen.getByLabelText('Address')).toHaveValue('http://app.test/answer')
  expect(at()).toBe(NEW)
  expect(api.last('POST /configs')?.body).toMatchObject({ adapter: { type: 'rest', url: 'http://app.test/answer', auth_env: 'APP_TOKEN' } })
})

test('New version starts from the old one and shows what changed', async () => {
  const api = setup()
  api.set('POST /configs', versioned('c2', 'support-assistant', 2, BODY))
  const { user } = open(`${NEW}?from=c1`)
  expect(await screen.findByText('Saving creates version 2. Version 1 and its runs stay as they are.')).toBeVisible()
  const changes = within(screen.getByRole('region', { name: 'What changes' }))
  expect(changes.getByText('Nothing yet.')).toBeVisible()
  const version = screen.getByLabelText('Prompt version')
  expect(version).toHaveValue('v1')
  await user.clear(version)
  await user.type(version, 'v2')
  const row = changes.getByRole('row', { name: /^Prompt version/ })
  expect(row).toHaveTextContent('v1')
  expect(row).toHaveTextContent('v2')
  expect(changes.getAllByRole('row')).toHaveLength(2)
  await user.click(save())
  expect(await screen.findByText('support-assistant v2 is saved.')).toBeVisible()
  expect(api.last('POST /configs')?.body).toEqual({ ...BODY, prompt_version: 'v2' })
})

test('the form says that model and prompt are a record and are not sent to the app', async () => {
  setup()
  open(NEW)
  expect(await screen.findByText(/a record of how the app was set up. EvalForge does not send it to the app/)).toBeVisible()
})

test('retrieval settings and tools are checked as you leave them', async () => {
  const api = setup()
  const { user } = open(NEW)
  await user.type(await screen.findByLabelText('Retrieval settings'), '[[1]')
  await user.tab()
  expect(screen.getByLabelText('Retrieval settings')).toHaveAccessibleDescription(/must be an object/)
  await user.type(screen.getByLabelText('Tools'), '[[')
  await user.tab()
  expect(screen.getByLabelText('Tools')).toHaveAccessibleDescription(/not valid JSON/)
  await user.click(save())
  expect(api.count('POST /configs')).toBe(0)
})

test('a new version keeps settings nobody touched exactly as they were', async () => {
  const api = setup()
  const old = { ...BODY, evaluators: [{ name: 'required_terms', params: { terms: [' 30 days '] } }] }
  api.set('GET /configs/c1', versioned('c1', 'support-assistant', 1, old))
  api.set('POST /configs', versioned('c2', 'support-assistant', 2, old))
  const { user } = open(`${NEW}?from=c1`)
  expect(await screen.findByText('Nothing yet.')).toBeVisible()
  await user.type(screen.getByLabelText('Prompt version'), '2')
  await user.click(save())
  await waitFor(() => expect(api.count('POST /configs')).toBe(1))
  expect(api.last('POST /configs')?.body).toMatchObject({ evaluators: old.evaluators })
})

test('a whole number too long for the browser is refused, not changed in silence', async () => {
  const api = setup()
  const { user } = open(NEW)
  await user.type(await screen.findByLabelText('Name'), 'mine')
  await user.type(screen.getByLabelText('Model'), 'm')
  await user.click(screen.getByRole('checkbox', { name: /^Correctness/ }))
  const retrieval = screen.getByLabelText('Retrieval settings')
  await user.type(retrieval, '{{"index": [[{{"id": 12345678901234567890}]}')
  await user.click(save())
  expect(retrieval).toHaveAccessibleDescription(/too long for a browser to keep exactly. Write it in quotes, or use the command line/)
  expect(api.count('POST /configs')).toBe(0)
})
