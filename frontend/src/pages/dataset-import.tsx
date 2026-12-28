import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { SPLITS, useRefreshDatasets } from '../api/datasets'
import type { Schema } from '../api/client'
import { useApi, useGet, useProject } from '../api/queries'
import { StatusLabel } from '../components/labels'
import { ErrorNotice, Field, Loading, Missing, PageHeading, Part, TableBox } from '../components/ui'
import { count, rate } from '../lib/format'
import { NotAllowed } from './not-allowed'

const MAX_FILE = 10 * 1024 * 1024
type Split = Schema<'VersionIn'>['split']
type Preview = Schema<'ImportPreview'>
const cases = (n: number) => (n === 1 ? '1 case' : `${count(n)} cases`)

function Problems({ preview }: { preview: Preview }) {
  const { errors = [], duplicates = [] } = preview
  return (
    <>
      <p><StatusLabel status="fail" text="The file has problems" /></p>
      <p>Nothing has been saved. Correct the file, then choose it again.</p>
      {duplicates.length > 0 && <p>{`Each case needs its own ID. These are used more than once: ${duplicates.join(', ')}`}</p>}
      {errors.length > 0 && (
        <TableBox label="Rows with problems">
          <table>
            <thead><tr><th>Row</th><th>Field</th><th>Problem</th></tr></thead>
            <tbody>
              {errors.map((e, i) => (
                <tr key={i}><th scope="row">{e.row || 'Whole file'}</th><td>{e.field ?? 'Whole row'}</td><td className="wrap roomy">{e.message}</td></tr>
              ))}
            </tbody>
          </table>
        </TableBox>
      )}
    </>
  )
}

export function DatasetImportPage() {
  const { datasetId = '' } = useParams()
  const { project, canWrite } = useProject()
  const api = useApi()
  const navigate = useNavigate()
  const refresh = useRefreshDatasets()
  const datasets = useGet('/datasets', { query: { limit: 200 } })
  const [split, setSplit] = useState<Split | null>(null)
  const [tooLarge, setTooLarge] = useState(false)
  const [tried, setTried] = useState(false)
  const check = useMutation({
    mutationFn: (file: File) => {
      const body = new FormData()
      body.set('file', file)
      return api.post('/datasets/{dataset_id}/import-preview', { path: { dataset_id: datasetId }, body })
    },
  })
  const save = useMutation({
    mutationFn: (body: Schema<'VersionIn'>) => api.post('/datasets/{dataset_id}/versions', { path: { dataset_id: datasetId }, body }),
    onSuccess: (version) => {
      void refresh()
      const saved = `${cases(version.case_count)} are imported as a draft. Publish it when you are ready to run it.`.replace('1 case are', '1 case is')
      void navigate(`/p/${project.id}/datasets/versions/${version.id}`, { state: { saved } })
    },
  })
  const choose = (file: File | undefined) => {
    check.reset()
    save.reset()
    setTooLarge(file !== undefined && file.size > MAX_FILE)
    if (file && file.size <= MAX_FILE) check.mutate(file)
  }
  if (!canWrite) return <NotAllowed title="Import cases" />
  const dataset = datasets.data?.items.find((d) => d.id === datasetId)
  if (datasets.data && !dataset && !datasets.data.next_cursor) return <Missing what="Dataset" />
  const preview = check.data
  const valid = preview?.valid ?? []
  const clean = preview && !preview.errors?.length && !preview.duplicates?.length
  const submit = () => {
    setTried(true)
    if (split) save.mutate({ split, cases: valid })
  }
  return (
    <>
      <PageHeading title={dataset ? `Import cases into ${dataset.name}` : 'Import cases'} />
      <Field label="Case file" hint="JSONL or CSV, up to 10 MB. The file is checked first and nothing is saved until you import it."
        error={tooLarge ? 'This file is larger than 10 MB. Split it into smaller datasets.' : undefined}>
        {(p) => <input {...p} type="file" accept=".jsonl,.ndjson,.csv" onClick={(e) => { e.currentTarget.value = '' }} onChange={(e) => choose(e.target.files?.[0])} />}
      </Field>
      <details>
        <summary>What the file must contain</summary>
        <p>Each line or row is one case. Only <code>case_id</code> and <code>input</code> are required. You can add <code>expected_output</code>, <code>reference_context</code>, <code>expected_tool_calls</code>, <code>tags</code>, <code>difficulty</code> and <code>metadata</code>.</p>
        <pre>{'{"case_id": "S001", "input": "How long does delivery take?", "expected_output": "3 to 5 days", "tags": ["delivery"]}'}</pre>
        <p>In a CSV file, separate tags with | and write the context, tool calls and metadata as JSON.</p>
      </details>
      <div role="status">{check.isPending && <Loading what="the file" />}</div>
      {check.isError && <ErrorNotice error={check.error} />}
      {preview && (
        <Part title="What was found">
          {clean ? (
            <>
              <p><StatusLabel status="pass" text={`${rate(valid.length, valid.length)} cases can be imported`} /></p>
              <fieldset className="choices" aria-describedby={tried && !split ? 'split-error' : undefined}>
                <legend>What are these cases for?</legend>
                {Object.entries(SPLITS).map(([value, [name, why]]) => (
                  <label key={value} className="check">
                    <input type="radio" name="split" checked={split === value} onChange={() => setSplit(value as Split)} />
                    <span><strong>{name}</strong> <span className="quiet">{why}</span></span>
                  </label>
                ))}
                {tried && !split && <p className="field-error" id="split-error">Choose what these cases are for.</p>}
              </fieldset>
              {save.isError && <ErrorNotice error={save.error} />}
              <div className="actions">
                <button type="button" className="primary" disabled={save.isPending} onClick={submit}>{`Import ${cases(valid.length)}`}</button>
                <Link className="button" to={`/p/${project.id}/datasets`}>Cancel</Link>
              </div>
            </>
          ) : <Problems preview={preview} />}
        </Part>
      )}
    </>
  )
}
