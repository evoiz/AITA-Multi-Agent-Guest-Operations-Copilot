import { useCallback } from 'react'
import { getTrace } from '../api/client'
import { usePolling } from '../hooks/usePolling'
import { useI18n } from '../i18n'
import { TraceRun } from './TraceRun'
import { ErrorNote } from '../ui/ErrorNote'

/**
 * The case's activity: one entry per pipeline stage. Polls only while the
 * agents are still running; when `active` flips off the hook performs one
 * final fetch and stops.
 */
export function TracePanel({ caseId, active }: { caseId: string; active: boolean }) {
  const { m } = useI18n()
  const fetcher = useCallback(() => getTrace(caseId), [caseId])
  const { data, error, loading } = usePolling(fetcher, 3000, { enabled: active })

  return (
    <section className="card stack stack--tight">
      <h2 className="card-title">{m.trace.title}</h2>
      <ErrorNote error={error} />
      {loading && !data && <p className="muted">{m.trace.loading}</p>}
      {data && data.length === 0 && <p className="muted">{m.trace.empty}</p>}
      {data?.map((run) => <TraceRun key={run.id} run={run} />)}
    </section>
  )
}
