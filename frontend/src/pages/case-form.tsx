import { useMutation } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useRefreshDatasets, useVersion } from '../api/datasets'
import type { Schema } from '../api/client'
import { useApi, useProject } from '../api/queries'
import { JsonField } from '../components/JsonField'
import { ErrorNotice, Field, Loading, Missing, PageHeading, fieldError, isMissing } from '../components/ui'
import { parseJson, splitList } from '../lib/json'
import { NotAllowed } from './not-allowed'

type Case = Schema<'CaseIn'>
const EMPTY = { case_id: '', input: '', expected_output: '', tags: '', difficulty: 'medium', reference_context: '', expected_tool_calls: '', metadata: '' }

export function CaseFormPage() {
  const { versionId = '' } = useParams()
  const { project, canWrite } = useProject()
  const api = useApi()
  const navigate = useNavigate()
  const refresh = useRefreshDatasets()
  const loaded = useVersion(versionId)
  const [form, setForm] = useState(EMPTY)
  const [tried, setTried] = useState(false)
  const back = `/p/${project.id}/datasets/versions/${versionId}`
  const json = {
    reference_context: parseJson(form.reference_context, 'list'),
    expected_tool_calls: parseJson(form.expected_tool_calls, 'list'),
    metadata: parseJson(form.metadata, 'object'),
  }
  const save = useMutation({
    mutationFn: () => api.post('/dataset-versions/{version_id}/cases', {
      path: { version_id: versionId },
      body: {
        case_id: form.case_id.trim(),
        input: form.input,
        expected_output: form.expected_output || null,
        tags: splitList(form.tags),
        difficulty: form.difficulty as Case['difficulty'],
        reference_context: (json.reference_context.value ?? []) as Case['reference_context'],
        expected_tool_calls: (json.expected_tool_calls.value ?? null) as Case['expected_tool_calls'],
        metadata: (json.metadata.value ?? {}) as Case['metadata'],
      },
    }),
    onSuccess: () => {
      void refresh()
      void navigate(back, { state: { saved: `Case ${form.case_id.trim()} is added.` } })
    },
  })
  if (!canWrite) return <NotAllowed title="Add a case" />
  if (isMissing(loaded.error)) return <Missing what="Dataset version" />
  if (!loaded.data) return loaded.error ? <ErrorNotice error={loaded.error} /> : <Loading what="the dataset" />
  if (loaded.data.status === 'published') {
    return (
      <>
        <PageHeading title="Add a case" />
        <p>This version is published, so it cannot change. <Link to={back}>Open it</Link> and clone it to a new draft first.</p>
      </>
    )
  }
  const wrong = { case_id: form.case_id.trim() ? undefined : 'Enter an ID, such as S101.', input: form.input ? undefined : 'Enter the question.' }
  const submit = (event: FormEvent) => {
    event.preventDefault()
    setTried(true)
    if (!wrong.case_id && !wrong.input && !Object.values(json).some((x) => x.error)) save.mutate()
  }
  const text = (name: keyof typeof form) => ({
    value: form[name],
    onChange: (e: { target: { value: string } }) => setForm({ ...form, [name]: e.target.value }),
  })
  const problem = (name: 'case_id' | 'input') => (tried ? wrong[name] : undefined) ?? fieldError(save.error, name)
  const jsonProps = (name: keyof typeof json) => ({
    value: form[name],
    check: tried,
    error: fieldError(save.error, name),
    onChange: (value: string) => setForm({ ...form, [name]: value }),
  })
  return (
    <>
      <PageHeading title={`Add a case to ${loaded.data.dataset_name} v${loaded.data.number}`} />
      <form className="page-form narrow" onSubmit={submit} noValidate>
        <Field label="Case ID" hint="Unique in this version." error={problem('case_id')}>{(p) => <input {...p} maxLength={200} {...text('case_id')} />}</Field>
        <Field label="Question" hint="What the app is asked." error={problem('input')}>{(p) => <textarea {...p} rows={3} {...text('input')} />}</Field>
        <Field label="Expected answer" hint="Optional. Correctness is judged against it." error={fieldError(save.error, 'expected_output')}>{(p) => <textarea {...p} rows={3} {...text('expected_output')} />}</Field>
        <Field label="Tags" hint="Separate them with commas. The tag critical means a release is blocked if this case fails." error={fieldError(save.error, 'tags')}>{(p) => <input {...p} {...text('tags')} />}</Field>
        <Field label="Difficulty">
          {(p) => <select {...p} {...text('difficulty')}><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option></select>}
        </Field>
        <JsonField label="Reference documents" hint={'Optional JSON list, such as [{"doc_id": "returns", "text": "You have 30 days."}]'} shape="list" {...jsonProps('reference_context')} />
        <JsonField label="Expected tool calls" hint={'Optional JSON list, such as [{"name": "lookup_order", "arguments": {"order_id": "A1"}}]'} shape="list" {...jsonProps('expected_tool_calls')} />
        <JsonField label="Metadata" hint={'Optional JSON object, such as {"required_terms": ["30 days"]}'} shape="object" {...jsonProps('metadata')} />
        {save.isError && <ErrorNotice error={save.error} />}
        <div className="actions">
          <button type="submit" className="primary" disabled={save.isPending}>Add case</button>
          <Link className="button" to={back}>Cancel</Link>
        </div>
      </form>
    </>
  )
}
