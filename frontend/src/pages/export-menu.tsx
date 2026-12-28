import { useMutation } from '@tanstack/react-query'
import { useRef } from 'react'
import { useApi } from '../api/queries'
import { ErrorNotice } from '../components/ui'

const FORMATS = [['markdown', 'Markdown'], ['json', 'JSON'], ['csv', 'CSV']] as const

/** Downloads the run. The file is fetched here, not linked, because an admin's request must name the project. */
export function ExportMenu({ runId, decisionId }: { runId: string; decisionId?: string }) {
  const api = useApi()
  const menu = useRef<HTMLDetailsElement>(null)
  const save = useMutation({
    mutationFn: (format: (typeof FORMATS)[number][0]) =>
      api.download('/runs/{run_id}/export', { path: { run_id: runId }, query: { format, gate_result_id: decisionId } }),
    onSuccess: ({ blob, name }) => {
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = name
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href), 10_000)
      if (menu.current) menu.current.open = false
    },
  })
  return (
    <details className="menu" ref={menu}>
      <summary>Export</summary>
      <div className="menu-items">
        {FORMATS.map(([format, name]) => (
          <button key={format} type="button" disabled={save.isPending} onClick={() => save.mutate(format)}>{name}</button>
        ))}
        <p className="quiet small">{decisionId ? 'Markdown and JSON include the release decision shown on this page. CSV holds the cases only.' : 'CSV holds the cases only.'}</p>
        {save.isError && <ErrorNotice error={save.error} />}
      </div>
    </details>
  )
}
