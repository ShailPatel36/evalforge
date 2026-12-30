import { useMutation, useQueryClient } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Link, NavLink } from 'react-router'
import meta from '../../demo-data/meta.json'
import { createApi, type Schema } from '../api/client'
import { SESSION, useSignedIn, type Session } from '../api/queries'

const SECTIONS = [['runs', 'Runs'], ['compare', 'Compare'], ['traces', 'Traces'], ['reviews', 'Reviews'], ['datasets', 'Datasets'], ['configs', 'Configurations'], ['policies', 'Policies']] as const

const day = (date: string) => new Date(date).toLocaleDateString('en-US', { dateStyle: 'long', timeZone: 'UTC' })

export function AppShell({ project, children }: { project?: Schema<'ProjectOut'>; children: ReactNode }) {
  const { admin } = useSignedIn()
  const isDemo = import.meta.env.MODE === 'demo'
  const client = useQueryClient()
  const signOut = useMutation({
    mutationFn: () => createApi().del('/session'),
    onSuccess: () => client.setQueryData<Session>(SESSION, 'left'),
  })
  return (
    <>
      <a className="skip" href="#main">Skip to content</a>
      <header className="top">
        {import.meta.env.MODE === 'demo' && <p className="saved">{`Saved demo from ${day(meta.recorded)}. Nothing can be changed.`}</p>}
        <div className="top-row">
          <Link className="wordmark" to="/">EvalForge</Link>
          {project && <p className="where"><strong>{project.name}</strong> {project.environment}</p>}
          <div className="top-actions">
            {admin && project && <Link to="/projects">All projects</Link>}
            {isDemo ? <Link to="/">Start of the demo</Link> : (
              <button type="button" className="plain" disabled={signOut.isPending} onClick={() => signOut.mutate()}>
                Sign out
              </button>
            )}
          </div>
        </div>
        {project && (
          <nav aria-label="Project">
            {SECTIONS.filter(([path]) => !(isDemo && path === 'reviews')).map(([path, name]) => (
              <NavLink key={path} to={`/p/${project.id}/${path}`}>{name}</NavLink>
            ))}
            {admin && <NavLink to={`/p/${project.id}/settings`}>Settings</NavLink>}
          </nav>
        )}
      </header>
      <main id="main" tabIndex={-1}>
        {signOut.isError && <p className="notice notice-error" role="alert">You are still signed in. {signOut.error.message}</p>}
        {project?.archived_at && (
          <p className="notice">This project is archived. It is read-only: nothing in it can be changed or run.</p>
        )}
        {children}
      </main>
    </>
  )
}
