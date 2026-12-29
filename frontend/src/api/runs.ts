import type { Schema } from './client'
import { useGet, useGetPages } from './queries'

export type Run = Schema<'RunDetail'>
const REFRESH_MS = 2000
export const isActive = (run: Run | undefined) => run?.status === 'queued' || run?.status === 'running'
export const finished = (run: Run) => (run.progress.succeeded ?? 0) + (run.progress.app_failed ?? 0) + (run.progress.skipped ?? 0)

/** Asks again every two seconds until the run has ended. */
export const useRun = (id: string) =>
  useGet('/runs/{run_id}', { path: { run_id: id } }, {
    enabled: id !== '',
    refresh: (query) => (isActive(query.state.data) ? REFRESH_MS : false),
  })

interface Provenance { dataset: { name: string; version: number; split: string }; config: { name: string; version: number } }
export const provenance = (run: Run) => run.provenance as unknown as Provenance
export const runName = (run: Run) => `${provenance(run).config.name} v${provenance(run).config.version}`

/** One case of a run, asked again until it has been answered and scored. */
export const useRunCase = (id: string) =>
  useGet('/run-cases/{run_case_id}', { path: { run_case_id: id } }, {
    refresh: (query) => (['pending', 'running'].includes(query.state.data?.status ?? '') ? REFRESH_MS : false),
  })

export const CASE_FILTERS = ['tag', 'status', 'cause', 'evaluator', 'result'] as const
export type CaseFilters = Partial<Record<(typeof CASE_FILTERS)[number], string>>
export const readFilters = (search: URLSearchParams): CaseFilters =>
  Object.fromEntries(CASE_FILTERS.map((name) => [name, search.get(name) || undefined]))

/** The run page and the case page share this list, so stepping through cases asks for nothing twice. */
export const useRunCases = (runId: string, run: Run | undefined, filters: CaseFilters) =>
  useGetPages(
    '/runs/{run_id}/cases',
    { path: { run_id: runId }, query: { ...filters, limit: 100 } as { limit: number } },
    { version: run && `${run.status} ${finished(run)}`, enabled: Boolean(run) },
  )
