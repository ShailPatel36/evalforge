import { useQueryClient } from '@tanstack/react-query'
import type { Schema } from './client'
import { useGet, useProject } from './queries'

export type Version = Schema<'VersionDetail'>
export const useVersion = (id: string) => useGet('/dataset-versions/{version_id}', { path: { version_id: id } }, { enabled: id !== '' })

/** Datasets, their versions and their cases all change together. */
export function useRefreshDatasets() {
  const client = useQueryClient()
  const { project } = useProject()
  return () => client.invalidateQueries({ predicate: ({ queryKey }) => queryKey[0] === project.id && String(queryKey[1]).startsWith('/dataset') })
}

export const SPLITS: Record<string, [string, string]> = {
  train: ['Train', 'Cases you look at while you change the app. A good score here proves little.'],
  calibration: ['Calibration', 'Cases that people also rate, to check that the judges can be trusted.'],
  holdout: ['Holdout', 'Cases kept aside for release decisions. Do not tune the app to them.'],
}
export const splitName = (split: string) => SPLITS[split]?.[0] ?? split
