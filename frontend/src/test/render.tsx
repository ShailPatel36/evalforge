import { render } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter } from 'react-router'
import { vi } from 'vitest'
import { App } from '../App'
import { routes } from '../router'

type Reply = unknown | Response | ((request: Sent) => unknown)
export interface Sent {
  method: string
  path: string
  query: URLSearchParams
  headers: Headers
  body: unknown
}

/** An error reply in the API's own shape. Made afresh for each request: Node breaks a Response that is copied
 *  again and again once memory is cleaned up, which looked like a lost connection. */
export const problem = (status: number, message: string, code = 'error', details: unknown[] = []) => () =>
  Response.json({ error: { code, message, details, request_id: 'req-1' } }, { status })

/** Stands in for the server. Keys look like "GET /runs/r1"; a request nobody planned for fails the test. */
export function fakeApi(replies: Record<string, Reply>) {
  const sent: Sent[] = []
  vi.stubGlobal('fetch', async (input: string, init: RequestInit = {}) => {
    const url = new URL(input, 'http://dashboard.test')
    const text = typeof init.body === 'string' ? JSON.parse(init.body) : init.body
    const request: Sent = {
      method: init.method ?? 'GET',
      path: url.pathname,
      query: url.searchParams,
      headers: new Headers(init.headers),
      body: text,
    }
    sent.push(request)
    const key = `${request.method} ${request.path}`
    if (!(key in replies)) throw new Error(`Unplanned request: ${key}`)
    let reply = replies[key]
    while (typeof reply === 'function') reply = await reply(request)
    if (reply instanceof Response) return reply
    return reply === undefined ? new Response(null, { status: 204 }) : Response.json(reply)
  })
  return {
    sent,
    set: (key: string, reply: Reply) => { replies[key] = reply },
    count: (key: string) => sent.filter((r) => `${r.method} ${r.path}` === key).length,
    last: (key: string) => sent.filter((r) => `${r.method} ${r.path}` === key).at(-1),
  }
}

/** Opens the whole app at an address. Without the usual pause after each key, long forms stay fast on a busy machine. */
export function open(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const at = () => router.state.location.pathname + router.state.location.search
  const view = render(<App router={router} />)
  return { ...view, router, at, user: userEvent.setup({ delay: null }) }
}
