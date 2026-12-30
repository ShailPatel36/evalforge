import { Navigate, Outlet, ScrollRestoration, useLocation, useParams, type RouteObject } from 'react-router'
import { ApiError } from './api/client'
import { ProjectContext, SessionContext, useGet, useSession, useSignedIn } from './api/queries'
import { AppShell } from './components/AppShell'
import { EmptyState, ErrorNotice, Loading, Missing } from './components/ui'
import { CaseFormPage } from './pages/case-form'
import { ConfigFormPage } from './pages/config-form'
import { ConfigsPage } from './pages/configs'
import { ComparePage } from './pages/compare'
import { DatasetImportPage } from './pages/dataset-import'
import { DatasetVersionPage } from './pages/dataset-version'
import { DatasetsPage } from './pages/datasets'
import { NewRunPage } from './pages/new-run'
import { PoliciesPage } from './pages/policies'
import { PolicyFormPage } from './pages/policy-form'
import { ProjectsPage } from './pages/projects'
import { AgreementPage } from './pages/agreement'
import { ProposalPage, ProposalsPage } from './pages/proposals'
import { ProposeCasePage } from './pages/propose-case'
import { ReviewItemPage } from './pages/review-item'
import { ReviewFormPage, ReviewSetPage, ReviewsPage } from './pages/reviews'
import { RunPage } from './pages/run'
import { RunCasePage } from './pages/run-case'
import { RunsPage } from './pages/runs'
import { SettingsPage } from './pages/settings'
import { SignInPage } from './pages/sign-in'
import { TourPage } from './pages/tour'
import { TracePage } from './pages/trace'
import { TracesPage } from './pages/traces'

/** Pages inside it can count on a session. This is the one place that leads to the sign-in page. */
function SignedIn() {
  const session = useSession()
  const { pathname, search } = useLocation()
  if (typeof session.data === 'string') {
    const next = pathname === '/' || session.data === 'left' ? '' : `?next=${encodeURIComponent(pathname + search)}`
    return <Navigate replace to={`/sign-in${next}`} state={{ ended: session.data === 'ended' }} />
  }
  if (session.data) return <SessionContext value={session.data}><Outlet /></SessionContext>
  if (session.error) return <main><ErrorNotice error={session.error} onRetry={() => session.refetch()} /></main>
  return <main><Loading what="your session" /></main>
}

function Home() {
  const { project } = useSignedIn()
  return <Navigate replace to={project ? `/p/${project.id}/runs` : '/projects'} />
}

/** The public demo opens with a tour, because its visitors have no project of their own. */
const Start = () => (import.meta.env.MODE === 'demo' ? <AppShell><TourPage /></AppShell> : <Home />)

const NotFound = ({ what }: { what: string }) => <AppShell><Missing what={what} /></AppShell>

function ProjectLayout() {
  const { projectId = '' } = useParams()
  const session = useSignedIn()
  const many = session.admin || import.meta.env.MODE === 'demo' // the demo holds more than one project
  const loaded = useGet('/projects/{project_id}', { path: { project_id: projectId } }, { enabled: many })
  const own = session.project?.id === projectId ? session.project : null
  const project = many ? loaded.data : own
  if (!project) {
    const status = loaded.error instanceof ApiError ? loaded.error.status : null
    if (!many || status === 404 || status === 422) return <NotFound what="Project" />
    if (loaded.error)
      return <AppShell><ErrorNotice error={loaded.error} onRetry={() => loaded.refetch()} /></AppShell>
    return <AppShell><Loading what="the project" /></AppShell>
  }
  const canWrite = session.scopes.includes('write') && !project.archived_at
  return (
    <ProjectContext value={{ project, canWrite }}>
      <AppShell project={project}><Outlet /></AppShell>
    </ProjectContext>
  )
}

function Projects() {
  return useSignedIn().admin ? <AppShell><ProjectsPage /></AppShell> : <Start />
}

/** Shown if a page itself breaks, instead of a blank screen. */
function Broken() {
  return (
    <main>
      <EmptyState title="This page stopped working">
        <p>Reload it to try again. Nothing you saved is affected.</p>
        <button type="button" onClick={() => window.location.reload()}>Reload</button>
      </EmptyState>
    </main>
  )
}

export const routes: RouteObject[] = [
  {
    element: <><ScrollRestoration /><Outlet /></>,
    errorElement: <Broken />,
    children: [
      { path: '/sign-in', element: <SignInPage /> },
      {
        element: <SignedIn />,
        children: [
          { path: '/', element: <Start /> },
          { path: '/projects', element: <Projects /> },
          {
            path: '/p/:projectId',
            element: <ProjectLayout />,
            children: [
              { index: true, element: <Navigate replace to="runs" /> },
              { path: 'runs', element: <RunsPage /> },
              { path: 'runs/new', element: <NewRunPage /> },
              { path: 'runs/:runId', element: <RunPage /> },
              { path: 'runs/:runId/cases/:runCaseId', element: <RunCasePage /> },
              { path: 'compare', element: <ComparePage /> },
              { path: 'traces', element: <TracesPage /> },
              { path: 'traces/:traceId', element: <TracePage /> },
              { path: 'traces/:traceId/propose', element: <ProposeCasePage /> },
              { path: 'reviews', element: <ReviewsPage /> },
              { path: 'reviews/new', element: <ReviewFormPage /> },
              { path: 'reviews/:setId', element: <ReviewSetPage /> },
              { path: 'reviews/:setId/agreement', element: <AgreementPage /> },
              { path: 'reviews/:setId/rate/:itemId?', element: <ReviewItemPage /> },
              { path: 'datasets', element: <DatasetsPage /> },
              { path: 'datasets/proposals', element: <ProposalsPage /> },
              { path: 'datasets/proposals/:proposalId', element: <ProposalPage /> },
              { path: 'datasets/:datasetId/import', element: <DatasetImportPage /> },
              { path: 'datasets/versions/:versionId', element: <DatasetVersionPage /> },
              { path: 'datasets/versions/:versionId/cases/new', element: <CaseFormPage /> },
              { path: 'configs', element: <ConfigsPage /> },
              { path: 'configs/new', element: <ConfigFormPage /> },
              { path: 'policies', element: <PoliciesPage /> },
              { path: 'policies/new', element: <PolicyFormPage /> },
              { path: 'settings', element: <SettingsPage /> },
              { path: '*', element: <Missing what="Page" /> },
            ],
          },
          { path: '*', element: <NotFound what="Page" /> },
        ],
      },
    ],
  },
]
