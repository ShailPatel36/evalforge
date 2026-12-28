import type { Schema } from '../api/client'

export const PROJECT: Schema<'ProjectOut'> = {
  id: 'p1',
  name: 'Support demo',
  environment: 'demo',
  app_type: 'rag',
  redact_fields: [],
  archived_at: null,
  created_at: '2026-12-01T10:00:00Z',
}
export const KEY_SESSION: Schema<'SessionOut'> = { admin: false, scopes: ['read', 'write'], project: PROJECT }
export const ADMIN_SESSION: Schema<'SessionOut'> = {
  admin: true,
  scopes: ['ingest', 'read', 'write'],
  project: null,
}
export const page = <T,>(...items: T[]) => ({ items, next_cursor: null })
