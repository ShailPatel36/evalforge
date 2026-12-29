import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import type { Schema } from '../api/client'
import { useApi, useGet, useProject } from '../api/queries'
import { JsonField } from '../components/JsonField'
import { PlainText } from '../components/PlainText'
import { ErrorNotice, Field, Loading, Missing, PageHeading, Part, TableBox, fieldError, isMissing } from '../components/ui'
import { configChanges, readSetting, settingFields, settingText, type Config, type EvaluatorInfo, type SettingField } from '../lib/config'
import { parseJson } from '../lib/json'
import { evaluatorName } from '../lib/names'
import { NotAllowed } from './not-allowed'

type Texts = Record<string, string>
const jsonText = (value: object | undefined) => (value && Object.keys(value).length ? JSON.stringify(value, null, 2) : '')

function SettingInput({ field, value, error, check, onChange }: {
  field: SettingField
  value: string
  error?: string
  check: boolean
  onChange: (value: string) => void
}) {
  if (field.kind === 'json')
    return <JsonField label={field.label} hint={field.hint} shape="object" value={value} check={check} error={error} onChange={onChange} />
  return (
    <Field label={field.label} hint={field.hint} error={error}>
      {(p) => field.kind === 'lines'
        ? <textarea {...p} rows={3} value={value} onChange={(e) => onChange(e.target.value)} />
        : field.kind === 'choice'
        ? <select {...p} value={value} onChange={(e) => onChange(e.target.value)}><option value="">{`Usual (${field.setting.default ? 'yes' : 'no'})`}</option><option value="true">Yes</option><option value="false">No</option></select>
        : <input {...p} inputMode={field.kind === 'number' ? 'decimal' : undefined} autoComplete="off" value={value} onChange={(e) => onChange(e.target.value)} />}
    </Field>
  )
}

function Form({ from, next, evaluators }: { from?: Schema<'VersionedOut'>; next?: number; evaluators: EvaluatorInfo[] }) {
  const api = useApi()
  const { project } = useProject()
  const client = useQueryClient()
  const navigate = useNavigate()
  const old = from?.body as unknown as Config | undefined
  const known = new Map(evaluators.map((e) => [e.name, e]))
  const [form, setForm] = useState<Texts>(() => ({
    name: from?.name ?? '',
    type: old?.adapter.type ?? 'mock',
    url: old?.adapter.type === 'rest' ? old.adapter.url : '',
    auth_env: old?.adapter.type === 'rest' ? old.adapter.auth_env ?? '' : '',
    target: old?.adapter.type === 'python' ? old.adapter.target : '',
    model: old?.model ?? '',
    prompt_version: old?.prompt_version ?? '',
    prompt_text: old?.prompt_text ?? '',
    retrieval: jsonText(old?.retrieval),
    tools: jsonText(old?.tools),
    seed: old?.seed == null ? '' : String(old.seed),
  }))
  const get = (name: string) => form[name] ?? ''
  const [chosen, setChosen] = useState<string[]>(() => (old?.evaluators ?? []).map((e) => e.name).filter((n) => known.has(n)))
  const [settings, setSettings] = useState<Record<string, Texts>>(() =>
    Object.fromEntries((old?.evaluators ?? []).filter((e) => known.has(e.name)).map((e) => [
      e.name, Object.fromEntries(settingFields(known.get(e.name)!).map((f) => [f.key, settingText(f, e.params?.[f.key])])),
    ])))
  const [tried, setTried] = useState(false)

  // Evaluators the old version had keep their place, so taking one out and back in is no change.
  const place = (name: string) => { const i = old?.evaluators.findIndex((e) => e.name === name) ?? -1; return i < 0 ? Infinity : i }
  const ordered = [...chosen].sort((a, b) => (place(a) === place(b) ? 0 : place(a) - place(b)))
  /** A setting nobody touched is sent as it was, not as this form would write it. */
  const readField = (name: string, field: SettingField): ReturnType<typeof readSetting> => {
    const text = settings[name]?.[field.key] ?? ''
    const before = old?.evaluators.find((e) => e.name === name)?.params?.[field.key]
    return field.kind === 'lines' && before !== undefined && text === settingText(field, before) ? { value: before } : readSetting(field, text)
  }
  const read = ordered.map((name) => ({
    name, fields: settingFields(known.get(name)!).map((field) => ({ field, ...readField(name, field) })),
  }))
  const [retrieval, tools] = [parseJson(get('retrieval'), 'object'), parseJson(get('tools'), 'list')]
  const seed = get('seed').trim()
  const type = get('type')
  const body: Config = {
    name: get('name').trim(),
    adapter: type === 'rest' ? { type, url: get('url').trim(), auth_env: get('auth_env').trim() || null }
      : type === 'python' ? { type, target: get('target').trim() } : { type: 'mock' },
    model: get('model').trim(),
    prompt_version: get('prompt_version'),
    prompt_text: get('prompt_text'),
    retrieval: (retrieval.value ?? {}) as Config['retrieval'],
    tools: (tools.value ?? []) as Config['tools'],
    evaluators: read.map(({ name, fields }) => ({
      name, params: Object.fromEntries(fields.filter((f) => f.value !== undefined).map((f) => [f.field.key, f.value])),
    })),
    seed: seed ? Number(seed) : null,
  }
  const wrong: Texts = {
    ...(!body.name && { name: 'Enter a name.' }),
    ...(type === 'rest' && !/^https?:\/\/\S+$/.test(get('url').trim()) && { url: 'Enter an address that starts with http:// or https://.' }),
    ...(type === 'python' && !/^[\w.]+:\w+$/.test(get('target').trim()) && { target: 'Write it as package.module:function.' }),
    ...(!body.model && { model: 'Enter the model the app uses, or none.' }),
    ...(seed && !/^-?\d{1,15}$/.test(seed) && { seed: 'Enter a whole number.' }),
    ...(!chosen.length && { evaluators: 'Choose at least one evaluator.' }),
  }
  const save = useMutation({
    mutationFn: () => api.post('/configs', { body }),
    onSuccess: (config) => {
      void client.invalidateQueries({ queryKey: [project.id, '/configs'] })
      const label = `${config.name} v${config.version}`
      const existed = next !== undefined && config.version < next
      void navigate(`/p/${project.id}/configs`, { state: { saved: existed ? `This is already saved as ${label}, so no new version was made.` : `${label} is saved.` } })
    },
  })
  const submit = (event: FormEvent) => {
    event.preventDefault()
    setTried(true)
    if (!Object.keys(wrong).length && !retrieval.error && !tools.error && !read.some((e) => e.fields.some((f) => f.error))) save.mutate()
  }
  const text = (name: string) => ({
    value: get(name),
    onChange: (e: { target: { value: string } }) => setForm({ ...form, [name]: e.target.value }),
  })
  const problem = (name: string, sent = name) => (tried ? wrong[name] : undefined) ?? fieldError(save.error, sent)
  const jsonProps = (name: string) => ({ value: get(name), check: tried, error: fieldError(save.error, name), onChange: (value: string) => setForm({ ...form, [name]: value }) })
  const changes = old ? configChanges(old, body) : []
  return (
    <form className="page-form" onSubmit={submit} noValidate>
      {from && next !== undefined && <p className="notice">{`Saving creates version ${next}. Version ${from.version} and its runs stay as they are.`}</p>}
      <Field label="Name" error={problem('name')}>{(p) => <input {...p} maxLength={200} readOnly={Boolean(from)} {...text('name')} />}</Field>
      <fieldset>
        <legend>The app to test</legend>
        <div className="field-grid">
          <Field label="How to reach the app">
            {(p) => <select {...p} {...text('type')}><option value="mock">Built-in mock app</option><option value="python">Python function</option><option value="rest">Web address (REST)</option></select>}
          </Field>
          {type === 'python' && (
            <Field label="Function" hint="package.module:function. The server must allow it." error={problem('target', 'adapter.python.target')}>{(p) => <input {...p} spellCheck={false} {...text('target')} />}</Field>
          )}
          {type === 'rest' && (
            <>
              <Field label="Address" hint="The server must allow this host." error={problem('url', 'adapter.rest.url')}>{(p) => <input {...p} type="url" spellCheck={false} {...text('url')} />}</Field>
              <Field label="Variable holding the credential" hint="Optional. The name of an environment variable on the worker, never the credential itself." error={fieldError(save.error, 'adapter.rest.auth_env')}>
                {(p) => <input {...p} spellCheck={false} autoComplete="off" {...text('auth_env')} />}
              </Field>
            </>
          )}
        </div>
      </fieldset>
      <fieldset aria-describedby={tried && wrong.evaluators ? 'evaluators-error' : undefined}>
        <legend>How answers are scored</legend>
        {evaluators.map((e) => {
          const on = read.find((x) => x.name === e.name)
          const refused = save.error?.message.includes(`'${e.name}'`) ? save.error : null
          return (
            <div key={e.name} className="choice">
              <label className="check">
                <input type="checkbox" checked={Boolean(on)} onChange={() => setChosen(on ? chosen.filter((n) => n !== e.name) : [...chosen, e.name])} />
                <span><strong>{evaluatorName(e.name)}</strong> <span className="quiet">{`${e.description}${e.kind === 'judge' ? ' Uses a language model.' : e.kind === 'custom' ? ' Your own code on this server.' : ''}`}</span></span>
              </label>
              {on && on.fields.length > 0 && (
                <div className="field-grid">
                  {on.fields.map(({ field, error }) => (
                    <SettingInput key={field.key} field={field} value={settings[e.name]?.[field.key] ?? ''} check={tried}
                      error={(tried ? error : undefined) ?? fieldError(refused, field.key)}
                      onChange={(value) => setSettings({ ...settings, [e.name]: { ...settings[e.name], [field.key]: value } })} />
                  ))}
                </div>
              )}
            </div>
          )
        })}
        {tried && wrong.evaluators && <p className="field-error" id="evaluators-error">{wrong.evaluators}</p>}
      </fieldset>
      <fieldset>
        <legend>What the app used</legend>
        <p className="hint">This part is a record of how the app was set up. EvalForge does not send it to the app, so keep it in step with the app yourself.</p>
        <div className="field-grid">
          <Field label="Model" error={problem('model')}>{(p) => <input {...p} {...text('model')} />}</Field>
          <Field label="Prompt version">{(p) => <input {...p} {...text('prompt_version')} />}</Field>
          <Field label="Seed" error={problem('seed')}>{(p) => <input {...p} inputMode="numeric" {...text('seed')} />}</Field>
        </div>
        <Field label="Prompt">{(p) => <textarea {...p} rows={4} {...text('prompt_text')} />}</Field>
        <JsonField label="Retrieval settings" hint={'Optional JSON object, such as {"articles": 3}'} shape="object" {...jsonProps('retrieval')} />
        <JsonField label="Tools" hint={'Optional JSON list, such as ["lookup_order"]'} shape="list" {...jsonProps('tools')} />
      </fieldset>
      {old && (
        <Part title="What changes">
          {changes.length === 0 ? <p>Nothing yet.</p> : (
            <TableBox label="Changes">
              <table>
                <thead><tr><th>Part</th><th>{`Version ${from?.version}`}</th><th>New version</th></tr></thead>
                <tbody>
                  {changes.map((c) => (
                    <tr key={c.name}><th scope="row">{c.name}</th><td className="roomy"><PlainText text={c.before} /></td><td className="roomy"><PlainText text={c.after} /></td></tr>
                  ))}
                </tbody>
              </table>
            </TableBox>
          )}
        </Part>
      )}
      {save.isError && <ErrorNotice error={save.error} />}
      <div className="actions">
        <button type="submit" className="primary" disabled={save.isPending}>Save configuration</button>
        <Link className="button" to={`/p/${project.id}/configs`}>Cancel</Link>
      </div>
    </form>
  )
}

export function ConfigFormPage() {
  const { canWrite } = useProject()
  const [search] = useSearchParams()
  const id = search.get('from') ?? ''
  const from = useGet('/configs/{config_id}', { path: { config_id: id } }, { enabled: id !== '' })
  const newest = useGet('/configs', { query: { name: from.data?.name, limit: 1 } }, { enabled: from.data !== undefined })
  const evaluators = useGet('/evaluators')
  const error = from.error ?? newest.error ?? evaluators.error
  if (!canWrite) return <NotAllowed title="New configuration" />
  if (isMissing(from.error)) return <Missing what="Configuration" />
  const ready = evaluators.data && (!id || (from.data && newest.data))
  return (
    <>
      <PageHeading title={from.data ? `New version of ${from.data.name}` : 'New configuration'} />
      {error && <ErrorNotice error={error} />}
      {ready ? (
        <Form from={from.data} next={from.data && (newest.data?.items[0]?.version ?? from.data.version) + 1} evaluators={evaluators.data} />
      ) : !error && <Loading what="the form" />}
    </>
  )
}
