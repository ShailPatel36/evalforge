import type { Schema } from '../api/client'
import { parseJson } from './json'
import { evaluatorName } from './names'
import { toNumber } from './numbers'

export type Config = Schema<'ConfigIn'>
export type EvaluatorInfo = Schema<'EvaluatorInfo'>

/** One setting of an evaluator, read from the JSON Schema the API sends. */
interface Setting { type?: string; title?: string; description?: string; default?: unknown; minimum?: number; maximum?: number; anyOf?: Setting[] }
/** A setting that may be left empty comes as "a number, or null". */
const settingsOf = (info: EvaluatorInfo) => Object.entries((info.params_schema.properties ?? {}) as Record<string, Setting>)
  .map(([key, setting]) => [key, { ...setting.anyOf?.find((s) => s.type !== 'null'), ...setting }] as const)

export interface SettingField { key: string; label: string; kind: 'text' | 'number' | 'lines' | 'json' | 'choice'; hint?: string; required: boolean; setting: Setting }
export function settingFields(info: EvaluatorInfo): SettingField[] {
  const required = (info.params_schema.required ?? []) as string[]
  return settingsOf(info).map(([key, setting]) => {
    const kind = setting.type === 'number' || setting.type === 'integer' ? 'number' : setting.type === 'array' ? 'lines' : setting.type === 'object' ? 'json' : setting.type === 'boolean' ? 'choice' : 'text'
    const title = setting.title ?? key
    return {
      key,
      label: title.charAt(0) + title.slice(1).toLowerCase(),
      kind,
      hint: [
        setting.description,
        kind === 'lines' && 'One on each line. Those named in a case are added.',
        kind === 'number' && setting.default != null && `${setting.default} if left empty.`,
      ].filter(Boolean).join(' ') || undefined,
      required: required.includes(key),
      setting,
    }
  })
}

export const settingText = (field: SettingField, value: unknown) =>
  value == null ? '' : field.kind === 'lines' ? (value as unknown[]).join('\n') : field.kind === 'json' ? JSON.stringify(value, null, 2) : String(value)

/** What a typed setting means. An empty one is left out, so the API's own default stays in force. */
export function readSetting({ kind, required, setting }: SettingField, text: string): { value?: unknown; error?: string } {
  if (!text.trim()) return required ? { error: 'This setting is needed.' } : {}
  if (kind === 'json') return parseJson(text, 'object')
  if (kind === 'lines') return { value: text.split('\n').map((x) => x.trim()).filter(Boolean) }
  if (kind === 'text') return { value: text }
  if (kind === 'choice') return { value: text === 'true' }
  const value = toNumber(text)
  const { minimum, maximum } = setting
  const whole = setting.type === 'integer' ? 'whole number' : 'number'
  if ((setting.type !== 'integer' || Number.isInteger(value)) && value >= (minimum ?? -Infinity) && value <= (maximum ?? Infinity)) return { value }
  return { error: maximum !== undefined ? `Enter a ${whole} from ${minimum ?? 0} to ${maximum}.` : minimum !== undefined ? `Enter a ${whole} of at least ${minimum}.` : `Enter a ${whole}.` }
}

export function adapterText(adapter: Config['adapter']) {
  if (adapter.type === 'mock') return 'Built-in mock app'
  if (adapter.type === 'python') return `Python function ${adapter.target}`
  return `Web address ${adapter.url}${adapter.auth_env ? `, credential from ${adapter.auth_env}` : ''}`
}
const json = (value: unknown) => (value && Object.keys(value).length ? JSON.stringify(value, null, 2) : '')

/** The config as labelled text, for reading and for comparing two versions. */
export function configFacts(config: Config): [string, string][] {
  return [
    ['App', adapterText(config.adapter)],
    ...config.evaluators.map(({ name, params }): [string, string] => [`Evaluator: ${evaluatorName(name)}`, json(params) || 'Usual settings']),
    ['Model', config.model],
    ['Prompt version', config.prompt_version ?? ''],
    ['Prompt', config.prompt_text ?? ''],
    ['Retrieval settings', json(config.retrieval)],
    ['Tools', json(config.tools)],
    ['Seed', config.seed == null ? '' : String(config.seed)],
  ]
}

export function configChanges(before: Config, after: Config) {
  const [old, now] = [new Map(configFacts(before)), new Map(configFacts(after))]
  return [...new Set([...old.keys(), ...now.keys()])]
    .map((name) => ({ name, before: old.get(name) || 'None', after: now.get(name) || 'None' }))
    .filter((c) => c.before !== c.after)
}
