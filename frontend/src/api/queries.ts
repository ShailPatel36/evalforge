import { QueryCache, QueryClient, MutationCache, useQuery, type Query } from '@tanstack/react-query'
import { createContext, useContext, useMemo } from 'react'
import { ApiError, createApi, type Options, type PathsWith, type Reply, type Schema } from './client'

export interface ProjectAccess {
  project: Schema<'ProjectOut'>
  canWrite: boolean
}
export const ProjectContext = createContext<ProjectAccess | null>(null)

export function useProject() {
  const access = useContext(ProjectContext)
  if (!access) throw new Error('This page must be inside a project')
  return access
}

/** The API for the open project, or for no project on the pages outside one. */
export function useApi() {
  const id = useContext(ProjectContext)?.project.id
  return useMemo(() => createApi(id), [id])
}

export const SESSION = ['session']
/** 'left' means the person signed out; 'ended' means the session stopped while a page was open. */
export type Session = Schema<'SessionOut'> | 'none' | 'left' | 'ended'
const isSignedOut = (error: unknown) => error instanceof ApiError && error.status === 401

/** Being signed out is an answer here, not an error, so it is asked once and then remembered. */
export function useSession() {
  return useQuery<Session>({
    queryKey: SESSION,
    queryFn: () => createApi().get('/session').catch((error: unknown) => {
      if (isSignedOut(error)) return 'none' as const
      throw error
    }),
    staleTime: 60_000,
  })
}

export const SessionContext = createContext<Schema<'SessionOut'> | null>(null)
/** For pages that are only ever shown to someone who is signed in. */
export function useSignedIn() {
  const session = useContext(SessionContext)
  if (!session) throw new Error('This page needs a session')
  return session
}

type Refresh<T> = (query: Query<T>) => number | false
/** Loads one API address. Its cache key starts with the project and path, which is what `useRefresh` clears. */
export function useGet<P extends PathsWith<'get'>>(
  path: P,
  options: Options<P, 'get'> = {},
  { enabled = true, refresh }: { enabled?: boolean; refresh?: Refresh<Reply<P, 'get'>> } = {},
) {
  const api = useApi()
  const project = useContext(ProjectContext)?.project.id ?? ''
  return useQuery<Reply<P, 'get'>>({
    queryKey: [project, path, options],
    queryFn: () => api.get(path, options),
    enabled,
    refetchInterval: refresh as never,
  })
}

/** Any request that finds the session over marks it so. The router then shows the sign-in page. */
export function createQueryClient() {
  const onError = (error: Error) => {
    if (isSignedOut(error)) client.setQueryData<Session>(SESSION, 'ended')
  }
  const client: QueryClient = new QueryClient({
    queryCache: new QueryCache({ onError }),
    mutationCache: new MutationCache({
      onError: (error, _v, _c, mutation) => { if (mutation.meta?.signIn !== true) onError(error) },
    }),
    // No silent retries: a failure is shown at once, with a button to try again.
    defaultOptions: { queries: { retry: false, networkMode: 'always' }, mutations: { networkMode: 'always' } },
  })
  return client
}
