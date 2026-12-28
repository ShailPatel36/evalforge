import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Navigate, useLocation, useSearchParams } from 'react-router'
import { createApi } from '../api/client'
import { SESSION, useSession } from '../api/queries'
import { ErrorNotice, Field } from '../components/ui'

/** Only this app's own pages. Anything else in the address is ignored. */
const inside = (next: string | null) => (next && /^\/(p\/|projects)/.test(next) ? next : '/')

export function SignInPage() {
  const session = useSession()
  const client = useQueryClient()
  const [search] = useSearchParams()
  const ended = (useLocation().state as { ended?: boolean } | null)?.ended
  const [key, setKey] = useState('')
  const signIn = useMutation({
    mutationFn: () => createApi().post('/session', { body: { key: key.trim() } }),
    onSuccess: (data) => {
      client.clear() // nothing one person loaded may stay for the next
      client.setQueryData(SESSION, data)
    },
    meta: { signIn: true },
  })
  if (session.data && typeof session.data !== 'string') return <Navigate replace to={inside(search.get('next'))} />

  const submit = (event: FormEvent) => {
    event.preventDefault()
    signIn.mutate()
  }
  return (
    <main className="sign-in">
      <title>Sign in | EvalForge</title>
      <h1>EvalForge</h1>
      <p>Test AI apps against fixed cases, see why they fail, and stop a worse version from being released.</p>
      {ended && !signIn.isError && <p className="notice">Your session has ended. Sign in again.</p>}
      <form onSubmit={submit}>
        <Field label="API key" hint="A project key opens that project. The admin key opens all of them.">
          {(props) => (
            <input {...props} type="password" autoComplete="off" required value={key} onChange={(e) => setKey(e.target.value)} />
          )}
        </Field>
        {signIn.isError && <ErrorNotice error={signIn.error} />}
        <button type="submit" className="primary" disabled={signIn.isPending}>Sign in</button>
      </form>
      <p className="quiet">The key is exchanged for a session that lasts 12 hours. This page does not store it.</p>
    </main>
  )
}
