import { useEffect, useId, useRef, type ReactNode } from 'react'
import { ApiError } from '../api/client'

export function PageHeading({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="page-heading">
      <title>{`${title} | EvalForge`}</title>
      <h1>{title}</h1>
      {children}
    </div>
  )
}

/** One titled part of a page. `anchor` lets a link on the page lead to it. */
export function Part({ title, anchor, children }: { title: string; anchor?: string; children: ReactNode }) {
  const id = useId()
  return <section className="part" id={anchor} tabIndex={anchor ? -1 : undefined} aria-labelledby={id}><h2 id={id}>{title}</h2>{children}</section>
}

export const Facts = ({ facts }: { facts: [string, string][] }) => (
  <dl className="facts">{facts.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
)

/** Says what was just saved, on the page the form leads to. */
export const Saved = ({ message }: { message?: string }) => (message ? <p className="notice" role="status">{message}</p> : null)

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <h2>{title}</h2>
      {children}
    </div>
  )
}

export const Loading = ({ what }: { what: string }) => <p className="loading" role="status">{`Loading ${what}...`}</p>

export function ErrorNotice({ error, onRetry }: { error: Error; onRetry?: () => void }) {
  const known = error instanceof ApiError ? error : null
  return (
    <div className="notice notice-error" role="alert">
      <p>{known ? error.message : 'Something went wrong on this page. Reload it to try again.'}</p>
      {known?.requestId && <p className="quiet">{`Request ID: ${known.requestId}`}</p>}
      {onRetry && <button type="button" onClick={onRetry}>Try again</button>}
    </div>
  )
}

interface ControlProps { id: string; 'aria-describedby'?: string; 'aria-invalid'?: true }
export function Field({ label, hint, error, children }: {
  label: string
  hint?: ReactNode
  error?: string
  children: (props: ControlProps) => ReactNode
}) {
  const id = useId()
  const notes = [hint ? `${id}-hint` : '', error ? `${id}-error` : ''].filter(Boolean).join(' ')
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {hint && <p className="hint" id={`${id}-hint`}>{hint}</p>}
      {children({ id, 'aria-describedby': notes || undefined, 'aria-invalid': error ? true : undefined })}
      {error && <p className="field-error" id={`${id}-error`}>{error}</p>}
    </div>
  )
}

/** The API's message for one field, if that field was refused. */
export function fieldError(error: Error | null, field: string) {
  if (!(error instanceof ApiError)) return undefined
  return error.details.find((d) => d.field === field)?.message
}

/** For an address that leads to nothing, or to something this key may not see. */
export const Missing = ({ what }: { what: string }) => (
  <>
    <PageHeading title={`${what} not found`} />
    <p>{import.meta.env.MODE === 'demo' ? 'The address may be wrong, or it may not be in the saved demo.' : 'The address may be wrong, or your key may not have access to it.'}</p>
  </>
)
export const isMissing = (error: Error | null) =>
  error instanceof ApiError && (error.status === 404 || (error.status === 422 && error.details.some((d) => d.field?.endsWith('_id'))))

/** Mount it to open it. The browser keeps the focus inside, and Escape closes it. */
export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  const id = useId()
  useEffect(() => {
    const dialog = ref.current
    if (dialog && !dialog.open) dialog.showModal()
  }, [])
  return (
    <dialog ref={ref} aria-labelledby={id} onClose={onClose}>
      <h2 id={id}>{title}</h2>
      {children}
    </dialog>
  )
}

export function ShowMore({ list }: { list: { hasNextPage: boolean; isFetchingNextPage: boolean; fetchNextPage: () => unknown } }) {
  if (!list.hasNextPage) return null
  return <button type="button" disabled={list.isFetchingNextPage} onClick={() => list.fetchNextPage()}>Show more</button>
}

/** Wide tables scroll inside their own box, so the page never scrolls sideways. */
export function TableBox({ label, children }: { label: string; children: ReactNode }) {
  return <div className="table-box" role="group" aria-label={label} tabIndex={0}>{children}</div>
}
