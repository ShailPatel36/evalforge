import { screen, waitFor, within } from '@testing-library/react'
import { KEY_SESSION, datasetVersion, page, testCase } from '../test/data'
import { fakeApi, open, problem } from '../test/render'

const READER = { ...KEY_SESSION, scopes: ['read'] }
const dataset = { id: 'd1', name: 'support', created_at: '2026-12-01T09:00:00Z', versions: [datasetVersion('v1', 1, { status: 'published', case_count: 100 }), datasetVersion('v2', 2)] }
const listed = (...items: ReturnType<typeof testCase>[]) => ({ items, next_cursor: null, matched: items.length, total: 2, lineage: {} })
const setup = (version = datasetVersion('v2', 2), session: unknown = KEY_SESSION) =>
  fakeApi({
    'GET /session': session,
    'GET /datasets': page(dataset),
    [`GET /dataset-versions/${version.id}`]: { ...version, dataset_name: 'support' },
    [`GET /dataset-versions/${version.id}/cases`]: listed(testCase('S001'), testCase('S002')),
  })
const file = (name = 'cases.jsonl', size?: number) => {
  const made = new File(['{}'], name)
  if (size) Object.defineProperty(made, 'size', { value: size })
  return made
}
const IMPORT = '/p/p1/datasets/d1/import'
const VERSION = '/p/p1/datasets/versions/v2'

test('the list shows every version with its state, split and size', async () => {
  setup()
  open('/p/p1/datasets')
  const link = await screen.findByRole('link', { name: 'support v1' })
  expect(link).toHaveAttribute('href', '/p/p1/datasets/versions/v1')
  expect(link.closest('tr')).toHaveTextContent(/Published.*Holdout.*100/)
  expect(screen.getByRole('link', { name: 'support v2' }).closest('tr')).toHaveTextContent(/Draft.*Holdout.*2/)
  expect(screen.getByRole('link', { name: 'Import a new version of support' })).toHaveAttribute('href', IMPORT)
})

test('a new dataset goes on to the import, and a taken name is explained', async () => {
  const api = setup()
  api.set('GET /datasets', page())
  api.set('POST /datasets', problem(409, "A dataset named 'support' already exists", 'conflict'))
  const { user, at } = open('/p/p1/datasets')
  expect(await screen.findByRole('heading', { name: 'No datasets yet' })).toBeVisible()
  await user.click(screen.getByRole('button', { name: 'New dataset' }))
  await user.type(screen.getByLabelText('Name'), 'support')
  await user.click(screen.getByRole('button', { name: 'Create dataset' }))
  expect(await screen.findByText("A dataset named 'support' already exists")).toBeVisible()
  api.set('POST /datasets', { ...dataset, versions: [] })
  api.set('GET /datasets', page({ ...dataset, versions: [] }))
  await user.click(screen.getByRole('button', { name: 'Create dataset' }))
  await waitFor(() => expect(at()).toBe(IMPORT))
  expect(await screen.findByRole('heading', { name: 'Import cases into support' })).toBeVisible()
})

test('preview lists bad rows by number and saves nothing', async () => {
  const api = setup()
  api.set('POST /datasets/d1/import-preview', { valid: [testCase('S001')], errors: [{ row: 3, field: 'input', message: 'Field required' }, { row: 0, field: null, message: 'Odd file' }], duplicates: [] })
  const { user } = open(IMPORT)
  await user.upload(await screen.findByLabelText('Case file'), file())
  const table = await screen.findByRole('group', { name: 'Rows with problems' })
  expect(within(table).getByRole('row', { name: /^3/ })).toHaveTextContent(/input.*Field required/)
  expect(within(table).getByRole('row', { name: /^Whole file/ })).toHaveTextContent('Odd file')
  expect(screen.getByText(/Nothing has been saved/)).toBeVisible()
  expect((api.last('POST /datasets/d1/import-preview')?.body as FormData).get('file')).toBeInstanceOf(File)
  expect(api.count('POST /datasets/d1/versions')).toBe(0)
})

test('import is blocked while there are bad rows or duplicates', async () => {
  const api = setup()
  api.set('POST /datasets/d1/import-preview', { valid: [testCase('S001')], errors: [], duplicates: ['S001'] })
  const { user, at } = open(IMPORT)
  const input = await screen.findByLabelText('Case file')
  await user.upload(input, file())
  expect(await screen.findByText(/used more than once: S001/)).toBeVisible()
  expect(screen.queryByRole('button', { name: /^Import/ })).toBeNull()

  const valid = [testCase('S001'), testCase('S002')]
  api.set('POST /datasets/d1/import-preview', { valid, errors: [], duplicates: [] })
  api.set('POST /datasets/d1/versions', datasetVersion('v2', 2))
  await user.upload(input, file())
  await user.click(await screen.findByRole('button', { name: 'Import 2 cases' }))
  expect(screen.getByText('Choose what these cases are for.')).toBeVisible()
  expect(api.count('POST /datasets/d1/versions')).toBe(0)
  await user.click(screen.getByRole('radio', { name: /^Holdout/ }))
  await user.click(screen.getByRole('button', { name: 'Import 2 cases' }))
  await waitFor(() => expect(at()).toBe(VERSION))
  expect(api.last('POST /datasets/d1/versions')?.body).toEqual({ split: 'holdout', cases: valid })
  expect(await screen.findByText(/2 cases are imported as a draft/)).toBeVisible()
})

test('a file over 10 MB is refused before upload', async () => {
  const api = setup()
  const { user } = open(IMPORT)
  await user.upload(await screen.findByLabelText('Case file'), file('big.csv', 10 * 1024 * 1024 + 1))
  expect(screen.getByText(/larger than 10 MB/)).toBeVisible()
  expect(api.count('POST /datasets/d1/import-preview')).toBe(0)
})

test('publish warns that the version can no longer change', async () => {
  const api = setup()
  const { user } = open(VERSION)
  await user.click(await screen.findByRole('button', { name: 'Publish' }))
  const dialog = within(screen.getByRole('dialog'))
  expect(dialog.getByText(/can no longer change/)).toBeVisible()
  expect(api.count('POST /dataset-versions/v2/publish')).toBe(0)
  const published = datasetVersion('v2', 2, { status: 'published' })
  api.set('POST /dataset-versions/v2/publish', () => {
    api.set('GET /dataset-versions/v2', { ...published, dataset_name: 'support' })
    return published
  })
  await user.click(dialog.getByRole('button', { name: 'Publish version' }))
  expect(await screen.findByText('Published')).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Publish' })).toBeNull()
})

test('an empty draft cannot be published', async () => {
  setup(datasetVersion('v2', 2, { case_count: 0 })).set('GET /dataset-versions/v2/cases', { ...listed(), total: 0 })
  open(VERSION)
  expect(await screen.findByRole('heading', { name: 'No cases yet' })).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Publish' })).toBeNull()
})

test('a published version offers Clone, not Add case', async () => {
  const api = setup(datasetVersion('v1', 1, { status: 'published' }))
  api.set('POST /dataset-versions/v1/clone', datasetVersion('v3', 3))
  api.set('GET /dataset-versions/v3', { ...datasetVersion('v3', 3), dataset_name: 'support' })
  api.set('GET /dataset-versions/v3/cases', listed(testCase('S001')))
  const { user, at } = open('/p/p1/datasets/versions/v1')
  const clone = await screen.findByRole('button', { name: 'Clone to a new draft' })
  expect(screen.queryByRole('link', { name: 'Add case' })).toBeNull()
  await user.click(clone)
  await waitFor(() => expect(at()).toBe('/p/p1/datasets/versions/v3'))
  expect(await screen.findByRole('link', { name: 'Add case' })).toBeVisible()
})

test('a read-only key can look but not change', async () => {
  setup(undefined, READER)
  const { unmount } = open(VERSION)
  expect(await screen.findByRole('rowheader', { name: 'S001' })).toBeVisible()
  expect(screen.queryByRole('button', { name: /Publish|Clone/ })).toBeNull()
  expect(screen.queryByRole('link', { name: 'Add case' })).toBeNull()
  unmount()
  open(IMPORT)
  expect(await screen.findByText(/Nothing can be changed here/)).toBeVisible()
})

test('cases filter by tag and open to show everything about them', async () => {
  const api = setup()
  api.set('GET /dataset-versions/v2/cases', (r: { query: URLSearchParams }) =>
    r.query.get('tag') ? { ...listed(testCase('S009', { tags: ['critical'], metadata: { required_terms: ['30 days'] } })), matched: 1 } : listed(testCase('S001'), testCase('S009', { tags: ['critical'] })))
  const { user, at } = open(VERSION)
  await user.click(await screen.findByRole('link', { name: 'critical' }))
  expect(at()).toBe(`${VERSION}?tag=critical`)
  expect(await screen.findByText('Showing 1 of 2')).toBeVisible()
  await user.click(screen.getByText('Question S009'))
  expect(screen.getByText('Answer S009')).toBeVisible()
  expect(screen.getByText(/"30 days"/)).toBeVisible()
  await user.click(screen.getByRole('link', { name: 'Show all cases' }))
  expect(at()).toBe(VERSION)
})

test('a manual case shows field errors beside the fields and keeps what was typed', async () => {
  const api = setup()
  api.set('POST /dataset-versions/v2/cases', problem(422, 'The request is not valid', 'invalid', [{ field: 'case_id', message: 'Too long' }]))
  const { user, at } = open(`${VERSION}/cases/new`)
  await user.click(await screen.findByRole('button', { name: 'Add case' }))
  expect(screen.getByLabelText('Case ID')).toHaveAccessibleDescription(/Enter an ID/)
  expect(screen.getByLabelText('Question')).toHaveAccessibleDescription(/Enter the question/)
  await user.type(screen.getByLabelText('Case ID'), 'S100')
  await user.type(screen.getByLabelText('Question'), 'Where is my order?')
  await user.type(screen.getByLabelText('Tags'), 'help, critical,')
  const tools = screen.getByLabelText('Expected tool calls')
  await user.type(tools, 'oops')
  await user.tab()
  expect(tools).toHaveAccessibleDescription(/not valid JSON/)
  await user.click(screen.getByRole('button', { name: 'Add case' }))
  expect(api.count('POST /dataset-versions/v2/cases')).toBe(0)
  await user.clear(tools)
  await user.type(tools, '[[{{"name": "lookup_order"}]')
  await user.click(screen.getByRole('button', { name: 'Add case' }))
  expect(await screen.findByText('Too long')).toBeVisible()
  expect(screen.getByLabelText('Question')).toHaveValue('Where is my order?')
  expect(api.last('POST /dataset-versions/v2/cases')?.body).toEqual({
    case_id: 'S100', input: 'Where is my order?', expected_output: null, tags: ['help', 'critical'], difficulty: 'medium',
    reference_context: [], expected_tool_calls: [{ name: 'lookup_order' }], metadata: {},
  })
  api.set('POST /dataset-versions/v2/cases', datasetVersion('v2', 2, { case_count: 3 }))
  await user.click(screen.getByRole('button', { name: 'Add case' }))
  await waitFor(() => expect(at()).toBe(VERSION))
  expect(await screen.findByText('Case S100 is added.')).toBeVisible()
})
