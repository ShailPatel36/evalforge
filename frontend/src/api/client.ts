import type { components, paths } from './schema'

export type Schema<Name extends keyof components['schemas']> = components['schemas'][Name]

type Method = 'get' | 'post' | 'delete'
/** The addresses that accept a method, for example every path with a GET. */
export type PathsWith<M extends Method> = {
  [P in keyof paths]: paths[P][M] extends { responses: unknown } ? P : never
}[keyof paths]
type Success<R> = R extends Record<number, unknown> ? R[keyof R & (200 | 201 | 202)] : never
export type Reply<P extends keyof paths, M extends Method> = paths[P][M] extends { responses: infer R }
  ? Success<R> extends { content: { 'application/json': infer T } } ? T : undefined
  : never
type Part<T, K extends string> = T extends { [key in K]?: infer V } ? NonNullable<V> : never
export interface Options<P extends keyof paths, M extends Method> {
  path?: Part<Part<paths[P][M], 'parameters'>, 'path'>
  query?: Part<Part<paths[P][M], 'parameters'>, 'query'>
  body?: Part<Part<Part<paths[P][M], 'requestBody'>, 'content'>, 'application/json'> | FormData
  headers?: Record<string, string>
}

export interface Detail { field?: string; message?: string }

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: Detail[] = [],
    readonly requestId: string | null = null,
  ) {
    super(message)
  }
}

const UNREACHABLE = 'EvalForge could not be reached. Check that it is running, then try again.'

function address(path: string, params: object = {}, query: object = {}) {
  const filled = path.replace(/\{(\w+)\}/g, (_, name: string) =>
    encodeURIComponent(String((params as Record<string, unknown>)[name])))
  const search = new URLSearchParams()
  for (const [name, value] of Object.entries(query))
    if (value !== undefined && value !== null && value !== '') search.set(name, String(value))
  return search.size ? `${filled}?${search}` : filled
}

async function problem(response: Response) {
  const text = await response.text()
  try {
    const { code, message, details, request_id } = JSON.parse(text).error
    return new ApiError(response.status, code, message, details, request_id)
  } catch {
    return new ApiError(response.status, 'http_error', `The server replied with status ${response.status}`)
  }
}

/** The public demo has no server: saved replies answer instead. The normal build leaves that code out. */
const send: typeof fetch = import.meta.env.MODE === 'demo'
  ? async (input, init) => (await import('./recorded')).recordedFetch(String(input), init)
  : (input, init) => fetch(input, init)

/** Calls the API with the session cookie. The key itself is never held by the page. */
export function createApi(projectId?: string) {
  async function request(method: Method, path: string, options: Options<never, never> = {}) {
    const { path: params, query, body, headers } = options as Options<keyof paths, Method>
    const isJson = body !== undefined && !(body instanceof FormData)
    let response: Response
    try {
      response = await send(address(path, params, query), {
        method: method.toUpperCase(),
        credentials: 'same-origin',
        headers: {
          'X-EvalForge': 'dashboard',
          ...(projectId ? { 'X-Project-Id': projectId } : {}),
          ...(isJson ? { 'Content-Type': 'application/json' } : {}),
          ...headers,
        },
        body: isJson ? JSON.stringify(body) : (body as FormData | undefined),
      })
    } catch {
      throw new ApiError(0, 'unreachable', UNREACHABLE)
    }
    if (!response.ok) throw await problem(response)
    return response
  }
  async function json(method: Method, path: string, options?: Options<never, never>) {
    const response = await request(method, path, options)
    return response.status === 204 ? undefined : response.json()
  }
  return {
    get: <P extends PathsWith<'get'>>(path: P, options?: Options<P, 'get'>): Promise<Reply<P, 'get'>> =>
      json('get', path, options as never),
    /** A file, with the name the server gave it. */
    download: async <P extends PathsWith<'get'>>(path: P, options?: Options<P, 'get'>) => {
      const response = await request('get', path, options as never)
      const name = /filename="([^"]+)"/.exec(response.headers.get('Content-Disposition') ?? '')?.[1] ?? 'download'
      return { blob: await response.blob(), name }
    },
    post: <P extends PathsWith<'post'>>(path: P, options?: Options<P, 'post'>): Promise<Reply<P, 'post'>> =>
      json('post', path, options as never),
    del: <P extends PathsWith<'delete'>>(path: P, options?: Options<P, 'delete'>): Promise<Reply<P, 'delete'>> =>
      json('delete', path, options as never),
  }
}
