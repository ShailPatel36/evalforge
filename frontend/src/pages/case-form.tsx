import { useMutation } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useRefreshDatasets, useVersion } from '../api/datasets'
import type { Schema } from '../api/client'
import { useApi, useProject } from '../api/queries'
import { CaseFields, useCaseFields } from '../components/CaseFields'
import { ErrorNotice, Loading, Missing, PageHeading, isMissing } from '../components/ui'
import { NotAllowed } from './not-allowed'

export function CaseFormPage() {
  const { versionId = '' } = useParams()
  const { project, canWrite } = useProject()
  const api = useApi()
  const navigate = useNavigate()
  const refresh = useRefreshDatasets()
  const loaded = useVersion(versionId)
  const fields = useCaseFields()
  const [tried, setTried] = useState(false)
  const back = `/p/${project.id}/datasets/versions/${versionId}`
  const save = useMutation({
    mutationFn: (body: Schema<'CaseIn'>) => api.post('/dataset-versions/{version_id}/cases', { path: { version_id: versionId }, body }),
    onSuccess: (_, { case_id }) => {
      void refresh()
      void navigate(back, { state: { saved: `Case ${case_id} is added.` } })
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
  const submit = (event: FormEvent) => {
    event.preventDefault()
    setTried(true)
    if (fields.value) save.mutate(fields.value)
  }
  return (
    <>
      <PageHeading title={`Add a case to ${loaded.data.dataset_name} v${loaded.data.number}`} />
      <form className="page-form narrow" onSubmit={submit} noValidate>
        <CaseFields fields={fields} tried={tried} refused={save.error} />
        {save.isError && <ErrorNotice error={save.error} />}
        <div className="actions">
          <button type="submit" className="primary" disabled={save.isPending}>Add case</button>
          <Link className="button" to={back}>Cancel</Link>
        </div>
      </form>
    </>
  )
}
