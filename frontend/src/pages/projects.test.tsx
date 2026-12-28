import { screen, within } from '@testing-library/react'
import { ADMIN_SESSION, PROJECT, page } from '../test/data'
import { fakeApi, open, problem } from '../test/render'

const ARCHIVED = { ...PROJECT, id: 'p2', name: 'Old', archived_at: '2026-12-02T00:00:00Z' }

test('creates a project and keeps what was typed when the network fails', async () => {
  const api = fakeApi({
    'GET /session': ADMIN_SESSION,
    'GET /projects': page(),
    'POST /projects': () => { throw new TypeError('Failed to fetch') },
  })
  const { user } = open('/projects')
  expect(await screen.findByText('No projects yet')).toBeVisible()
  await user.click(screen.getByRole('button', { name: 'New project' }))
  await user.type(screen.getByLabelText('Name'), 'Support')
  await user.type(screen.getByLabelText('Environment'), 'staging')
  await user.selectOptions(screen.getByLabelText('Application type'), 'rag')
  await user.click(screen.getByRole('button', { name: 'Create project' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('EvalForge could not be reached')
  expect(screen.getByLabelText('Name')).toHaveValue('Support')
  api.set('POST /projects', PROJECT)
  api.set('GET /projects', page(PROJECT))
  await user.click(screen.getByRole('button', { name: 'Create project' }))
  expect(await screen.findByRole('link', { name: 'Support demo' })).toHaveAttribute('href', '/p/p1/runs')
  expect(api.last('POST /projects')?.body).toEqual({ name: 'Support', environment: 'staging', app_type: 'rag' })
})

test('field errors from the API appear beside the field', async () => {
  fakeApi({
    'GET /session': ADMIN_SESSION,
    'GET /projects': page(),
    'POST /projects': problem(422, 'The request is not valid', 'invalid_input', [
      { field: 'environment', message: 'String should have at most 100 characters' },
    ]),
  })
  const { user } = open('/projects')
  await user.click(await screen.findByRole('button', { name: 'New project' }))
  await user.type(screen.getByLabelText('Name'), 'a')
  await user.type(screen.getByLabelText('Environment'), 'b')
  await user.click(screen.getByRole('button', { name: 'Create project' }))
  expect(await screen.findByText('String should have at most 100 characters')).toBeVisible()
  expect(screen.getByLabelText('Environment')).toBeInvalid()
})

test('archiving needs the project name typed', async () => {
  const api = fakeApi({
    'GET /session': ADMIN_SESSION,
    'GET /projects': page(PROJECT),
    'POST /projects/p1/archive': { ...PROJECT, archived_at: '2026-12-02T00:00:00Z' },
  })
  const { user } = open('/projects')
  await user.click(await screen.findByRole('button', { name: 'Archive Support demo' }))
  const dialog = screen.getByRole('dialog')
  const confirm = within(dialog).getByRole('button', { name: 'Archive project' })
  expect(dialog).toHaveTextContent('cannot be undone')
  expect(confirm).toBeDisabled()
  await user.type(within(dialog).getByLabelText('Type Support demo to confirm'), 'Support demo')
  await user.click(confirm)
  expect(api.count('POST /projects/p1/archive')).toBe(1)
})

test('archived projects are hidden until asked for, then marked read-only', async () => {
  const api = fakeApi({
    'GET /session': ADMIN_SESSION,
    'GET /projects': (r: { query: URLSearchParams }) =>
      r.query.get('include_archived') === 'true' ? page(PROJECT, ARCHIVED) : page(PROJECT),
  })
  const { user } = open('/projects')
  await screen.findByRole('link', { name: 'Support demo' })
  await user.click(screen.getByLabelText('Show archived projects'))
  const row = (await screen.findByRole('link', { name: 'Old' })).closest('tr')!
  expect(row).toHaveTextContent('Read-only')
  expect(within(row).queryByRole('button')).toBeNull()
  expect(api.count('GET /projects')).toBe(2)
})

test('an archived project shows Read-only on its pages', async () => {
  fakeApi({ 'GET /session': ADMIN_SESSION, 'GET /projects/p2': ARCHIVED, 'GET /runs': page() })
  open('/p/p2/runs')
  expect(await screen.findByText(/This project is archived\. It is read-only/)).toBeVisible()
})

test('a failed load offers Try again', async () => {
  const api = fakeApi({ 'GET /session': ADMIN_SESSION, 'GET /projects': problem(503, 'The database is not available') })
  const { user } = open('/projects')
  expect(await screen.findByRole('alert')).toHaveTextContent('The database is not available')
  expect(screen.getByRole('alert')).toHaveTextContent('req-1')
  api.set('GET /projects', page(PROJECT))
  await user.click(screen.getByRole('button', { name: 'Try again' }))
  expect(await screen.findByRole('link', { name: 'Support demo' })).toBeVisible()
})
