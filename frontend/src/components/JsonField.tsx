import { useState } from 'react'
import { parseJson, type Shape } from '../lib/json'
import { Field } from './ui'

/** Text that must be JSON. It is checked when you leave it, or as soon as `check` is set. */
export function JsonField({ label, hint, shape, value, check, error, onChange }: {
  label: string
  hint?: string
  shape: Shape
  value: string
  check?: boolean
  error?: string
  onChange: (value: string) => void
}) {
  const [left, setLeft] = useState(false)
  const wrong = left || check ? parseJson(value, shape).error : undefined
  return (
    <Field label={label} hint={hint} error={wrong ?? error}>
      {(p) => (
        <textarea {...p} className="code" rows={4} spellCheck={false} value={value}
          onChange={(e) => { setLeft(false); onChange(e.target.value) }} onBlur={() => setLeft(true)} />
      )}
    </Field>
  )
}
