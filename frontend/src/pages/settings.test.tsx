import { screen, waitFor, within } from '@testing-library/react'
import type { Schema } from '../api/client'
import { ADMIN_SESSION, KEY_SESSION, PROJECT, page } from '../test/data'
import { fakeApi, open, problem } from '../test/render'

const key = (id: string, name: string, more: Partial<Schema<'ApiKeyInfo'>> = {}): Schema<'ApiKeyInfo'> => ({
  id, name, last4: 'wxyz', scopes: ['read', 'write'], created_at: '2026-12-01T09:00:00Z', revoked_at: null, ...more,
})
const URL = '/p/p1/settings'
const setup = (keys = [key('k1', 'CI'), key('k2', '', { revoked_at: '2026-12-02T09:00:00Z', scopes: ['ingest'] })]) =>
  fakeApi({ 'GET /session': ADMIN_SESSION, 'GET /projects': page(PROJECT), 'GET /projects/p1': PROJECT, 'GET /projects/p1/api-keys': page(...keys), 'GET /runs': page() })

test('keys are listed by name and last four characters, with what they may do', async () => {
  setup()
  open(URL)
  const row = (await screen.findByRole('rowheader', { name: 'CI' })).closest('tr')!
  expect(row).toHaveTextContent(/ends in wxyz.*Read, Write.*In use/)
  const old = screen.getByRole('rowheader', { name: 'No name' }).closest('tr')!
  expect(old).toHaveTextContent(/Send traces.*Revoked/)
  expect(within(old).queryByRole('button')).toBeNull()
})

test('a new key is shown once with Copy and is gone after closing', async () => {
  const api = setup()
  api.set('POST /projects/p1/api-keys', { key: 'ef_secret_once' })
  const { user, container } = open(URL)
  await user.click(await screen.findByRole('button', { name: 'New key' }))
  const dialog = within(screen.getByRole('dialog'))
  await user.click(dialog.getByRole('button', { name: 'Create key' }))
  expect(dialog.getByText('Choose at least one.')).toBeVisible()
  await user.type(dialog.getByLabelText('Name'), 'Laptop')
  await user.click(dialog.getByLabelText(/^Read/))
  await user.click(dialog.getByRole('button', { name: 'Create key' }))
  expect(await dialog.findByLabelText('Your new key')).toHaveValue('ef_secret_once')
  expect(dialog.getByText(/shown only now/)).toBeVisible()
  expect(api.last('POST /projects/p1/api-keys')?.body).toEqual({ name: 'Laptop', scopes: ['read'] })
  await user.click(dialog.getByRole('button', { name: 'Copy' }))
  expect(await dialog.findByText('Copied.')).toBeVisible()
  expect(await navigator.clipboard.readText()).toBe('ef_secret_once')
  await user.click(dialog.getByRole('button', { name: 'Done' }))
  expect(container.innerHTML).not.toContain('ef_secret_once')
  expect(api.count('GET /projects/p1/api-keys')).toBe(2)
  await user.click(screen.getByRole('button', { name: 'New key' }))
  expect(screen.queryByLabelText('Your new key')).toBeNull()
})

test('when copying is not possible, it says to copy by hand', async () => {
  const api = setup()
  api.set('POST /projects/p1/api-keys', { key: 'ef_secret_once' })
  const { user } = open(URL)
  await user.click(await screen.findByRole('button', { name: 'New key' }))
  await user.click(screen.getByLabelText(/^Read/))
  await user.click(screen.getByRole('button', { name: 'Create key' }))
  await screen.findByLabelText('Your new key')
  navigator.clipboard.writeText = () => Promise.reject(new Error('blocked'))
  await user.click(screen.getByRole('button', { name: 'Copy' }))
  expect(await screen.findByText(/Select the key and copy it yourself/)).toBeVisible()
})

test('revoke names the key and says what will stop working', async () => {
  const api = setup()
  const { user } = open(URL)
  await user.click(await screen.findByRole('button', { name: 'Revoke CI' }))
  const dialog = within(screen.getByRole('dialog', { name: 'Revoke CI, ending in wxyz?' }))
  expect(dialog.getByText(/Anything that signs in with this key stops working at once/)).toBeVisible()
  api.set('POST /projects/p1/api-keys/k1/revoke', problem(500, 'Database is busy'))
  await user.click(dialog.getByRole('button', { name: 'Revoke key' }))
  expect(await dialog.findByText('Database is busy')).toBeVisible()
  const revoked = key('k1', 'CI', { revoked_at: '2026-12-03T09:00:00Z' })
  api.set('POST /projects/p1/api-keys/k1/revoke', () => { api.set('GET /projects/p1/api-keys', page(revoked)); return revoked })
  await user.click(dialog.getByRole('button', { name: 'Revoke key' }))
  await waitFor(() => expect(screen.getByRole('rowheader', { name: 'CI' }).closest('tr')).toHaveTextContent('Revoked'))
  expect(screen.queryByRole('dialog')).toBeNull()
})

test('archive requires typing the project name', async () => {
  const api = setup()
  const { user } = open(URL)
  await user.click(await screen.findByRole('button', { name: 'Archive project' }))
  const dialog = within(screen.getByRole('dialog'))
  const confirm = dialog.getByRole('button', { name: 'Archive project' })
  expect(confirm).toBeDisabled()
  await user.type(dialog.getByRole('textbox'), 'Support demo')
  api.set('POST /projects/p1/archive', () => {
    const archived = { ...PROJECT, archived_at: '2026-12-03T09:00:00Z' }
    api.set('GET /projects/p1', archived)
    return archived
  })
  await user.click(confirm)
  expect(await screen.findByText(/This project is archived/)).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Archive project' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'New key' })).toBeNull()
  // A leaked key must always be stoppable.
  expect(screen.getByRole('button', { name: 'Revoke CI' })).toBeVisible()
})

test('a project key sees neither the page nor its link', async () => {
  const api = fakeApi({ 'GET /session': KEY_SESSION, 'GET /runs': page() })
  const { unmount } = open('/p/p1/runs')
  expect(await screen.findByRole('link', { name: 'Policies' })).toBeVisible()
  expect(screen.queryByRole('link', { name: 'Settings' })).toBeNull()
  unmount()
  open(URL)
  expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeVisible()
  expect(api.sent.some((r) => r.path.includes('api-keys'))).toBe(false)
})
