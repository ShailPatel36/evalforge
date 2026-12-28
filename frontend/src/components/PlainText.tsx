import { useState } from 'react'
import { count } from '../lib/format'

const SHORT = 2000

/** Text from an app, a judge or a dataset. It is only ever shown as text, whatever it holds. */
export function PlainText({ text, code }: { text: string; code?: boolean }) {
  const [all, setAll] = useState(false)
  const cut = !all && text.length > SHORT
  // Half an emoji at the cut would show as a broken character.
  const shown = cut ? text.slice(0, SHORT).replace(/[\uD800-\uDBFF]$/, '') : text
  return (
    <>
      <div className={code ? 'text code' : 'text'} dir="auto">{shown}</div>
      {cut && <button type="button" onClick={() => setAll(true)}>{`Show all ${count(text.length)} characters`}</button>}
    </>
  )
}

/** Anything JSON can hold. Text stays as it is, and the rest is laid out to be read. */
export const PlainValue = ({ value }: { value: unknown }) =>
  typeof value === 'string' ? <PlainText text={value} /> : <PlainText code text={JSON.stringify(value, null, 2) ?? ''} />
