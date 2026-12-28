import { screen } from '@testing-library/react'
import { ADMIN_SESSION, KEY_SESSION, PROJECT, page } from '../test/data'
import { fakeApi, open, problem } from '../test/render'

const signedOut = problem(401, 'Your session has ended. Sign in again', 'unauthorized')
const runs = { 'GET /runs': page(), 'GET /projects/p1': PROJECT }

test('401 sends the user to sign-in and back to the same page', async () => {
  const api = fakeApi({ 'GET /session': signedOut, 'POST /session': KEY_SESSION, ...runs })
  const { user, at } = open('/p/p1/runs?status=failed')
  await user.type(await screen.findByLabelText('API key'), 'ef_secret')
  expect(api.count('GET /session')).toBe(1) // asking again and again would flood the server
  api.set('GET /session', KEY_SESSION)
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
  expect(await screen.findByRole('heading', { name: 'Runs' })).toBeVisible()
  expect(at()).toBe('/p/p1/runs?status=failed')
  expect(api.last('POST /session')?.body).toEqual({ key: 'ef_secret' })
})

test('a session that ends while a page is open also leads to sign-in', async () => {
  const api = fakeApi({ 'GET /session': KEY_SESSION, ...runs, 'GET /runs': signedOut })
  api.set('GET /session', () => (api.count('GET /runs') ? signedOut.clone() : KEY_SESSION))
  const { at } = open('/p/p1/runs')
  expect(await screen.findByText('Your session has ended. Sign in again.')).toBeVisible()
  expect(at()).toBe('/sign-in?next=%2Fp%2Fp1%2Fruns')
  expect(api.count('GET /session')).toBeLessThanOrEqual(2)
  expect(api.count('GET /runs')).toBe(1)
})

test('a wrong key is explained and nothing is kept in browser storage', async () => {
  fakeApi({ 'GET /session': signedOut, 'POST /session': problem(401, 'Missing or unknown API key') })
  const { user } = open('/sign-in')
  await user.type(await screen.findByLabelText('API key'), 'ef_wrong')
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Missing or unknown API key')
  expect(localStorage.length + sessionStorage.length).toBe(0)
})

test.each(['https://evil.test/', '//evil.test', '/\\evil.test'])('never follows next=%s', async (next) => {
  fakeApi({ 'GET /session': KEY_SESSION, ...runs })
  const { at } = open(`/sign-in?next=${encodeURIComponent(next)}`)
  await screen.findByRole('heading', { name: 'Runs' })
  expect(at()).toBe('/p/p1/runs')
})

test('a project key opens its own project and never sees the project list', async () => {
  const api = fakeApi({ 'GET /session': KEY_SESSION, ...runs })
  const { at } = open('/')
  await screen.findByRole('heading', { name: 'Runs' })
  expect(at()).toBe('/p/p1/runs')
  expect(api.count('GET /projects')).toBe(0)
  expect(screen.queryByRole('link', { name: 'All projects' })).toBeNull()
})

test('a project key cannot open another project by its address', async () => {
  const api = fakeApi({ 'GET /session': KEY_SESSION, ...runs })
  open('/p/other/runs')
  expect(await screen.findByRole('heading', { name: 'Project not found' })).toBeVisible()
  expect(api.count('GET /runs')).toBe(0)
})

test('signing out ends the session on the server and forgets loaded data', async () => {
  const api = fakeApi({ 'GET /session': KEY_SESSION, 'DELETE /session': undefined, ...runs })
  const { user, at } = open('/p/p1/runs')
  const button = await screen.findByRole('button', { name: 'Sign out' })
  api.set('GET /session', signedOut)
  await user.click(button)
  expect(await screen.findByLabelText('API key')).toHaveValue('')
  expect(at()).toBe('/sign-in')
  expect(api.count('GET /session')).toBeLessThanOrEqual(2)
  expect(api.last('DELETE /session')?.headers.get('X-EvalForge')).toBe('dashboard')
})

test('the admin key names the open project in every request', async () => {
  const api = fakeApi({ 'GET /session': ADMIN_SESSION, ...runs })
  open('/p/p1/runs')
  await screen.findByRole('heading', { name: 'Runs' })
  expect(api.last('GET /runs')?.headers.get('X-Project-Id')).toBe('p1')
})
