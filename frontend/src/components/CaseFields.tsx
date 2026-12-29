import { useState } from 'react'
import type { Schema } from '../api/client'
import { parseJson, splitList } from '../lib/json'
import { JsonField } from './JsonField'
import { Field, fieldError } from './ui'

type Case = Schema<'CaseIn'>
const pretty = (value: unknown, empty: boolean) => (empty ? '' : JSON.stringify(value, null, 2))
const toText = (c: Partial<Case>) => ({
  case_id: c.case_id ?? '',
  input: c.input ?? '',
  expected_output: c.expected_output ?? '',
  tags: (c.tags ?? []).join(', '),
  difficulty: c.difficulty ?? 'medium',
  reference_context: pretty(c.reference_context, !c.reference_context?.length),
  expected_tool_calls: pretty(c.expected_tool_calls, c.expected_tool_calls == null),
  metadata: pretty(c.metadata, !Object.keys(c.metadata ?? {}).length),
})

/** What is typed about one test case, starting from `start`. `value` is null while something is wrong. */
export function useCaseFields(start: Partial<Case> = {}) {
  const [text, setText] = useState(() => toText(start))
  const json = {
    reference_context: parseJson(text.reference_context, 'list'),
    expected_tool_calls: parseJson(text.expected_tool_calls, 'list'),
    metadata: parseJson(text.metadata, 'object'),
  }
  const wrong = { case_id: text.case_id.trim() ? undefined : 'Enter an ID, such as S101.', input: text.input.trim() ? undefined : 'Enter the question.' }
  const value: Case | null = wrong.case_id || wrong.input || Object.values(json).some((x) => x.error) ? null : {
    case_id: text.case_id.trim(),
    input: text.input,
    expected_output: text.expected_output || null,
    tags: splitList(text.tags),
    difficulty: text.difficulty as Case['difficulty'],
    reference_context: (json.reference_context.value ?? []) as Case['reference_context'],
    expected_tool_calls: (json.expected_tool_calls.value ?? null) as Case['expected_tool_calls'],
    metadata: (json.metadata.value ?? {}) as Case['metadata'],
  }
  return { text, setText, wrong, value }
}

/** `refused` is what the API said. Its field names start with `prefix` when the case is part of a larger request. */
export function CaseFields({ fields, tried, refused, prefix = '' }: { fields: ReturnType<typeof useCaseFields>; tried: boolean; refused: Error | null; prefix?: string }) {
  const { text, setText, wrong } = fields
  type Name = keyof typeof text
  const typed = (name: Name) => ({
    value: text[name],
    onChange: (e: { target: { value: string } }) => setText({ ...text, [name]: e.target.value }),
  })
  const said = (name: Name) => fieldError(refused, prefix + name)
  const problem = (name: 'case_id' | 'input') => (tried ? wrong[name] : undefined) ?? said(name)
  const json = (name: Name) => ({ value: text[name], check: tried, error: said(name), onChange: (value: string) => setText({ ...text, [name]: value }) })
  return (
    <>
      <Field label="Case ID" hint="Unique in this version." error={problem('case_id')}>{(p) => <input {...p} maxLength={200} {...typed('case_id')} />}</Field>
      <Field label="Question" hint="What the app is asked." error={problem('input')}>{(p) => <textarea {...p} rows={3} {...typed('input')} />}</Field>
      <Field label="Expected answer" hint="Optional. Correctness is judged against it." error={said('expected_output')}>{(p) => <textarea {...p} rows={3} {...typed('expected_output')} />}</Field>
      <Field label="Tags" hint="Separate them with commas. The tag critical means a release is blocked if this case fails." error={said('tags')}>{(p) => <input {...p} {...typed('tags')} />}</Field>
      <Field label="Difficulty">
        {(p) => <select {...p} {...typed('difficulty')}><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option></select>}
      </Field>
      <JsonField label="Reference documents" hint={'Optional JSON list, such as [{"doc_id": "returns", "text": "You have 30 days."}]'} shape="list" {...json('reference_context')} />
      <JsonField label="Expected tool calls" hint={'Optional JSON list, such as [{"name": "lookup_order", "arguments": {"order_id": "A1"}}]'} shape="list" {...json('expected_tool_calls')} />
      <JsonField label="Metadata" hint={'Optional JSON object, such as {"required_terms": ["30 days"]}'} shape="object" {...json('metadata')} />
    </>
  )
}
