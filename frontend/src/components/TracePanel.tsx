import { useEffect, useState } from 'react'
import { ApiError, getTrace, type AgentEvent, type AgentRunTrace } from '../api/client'

const EVENT_LABEL: Record<AgentEvent['event_type'], string> = {
  llm_call: 'prompt sent',
  llm_response: 'validated output',
  tool_call: 'tool called',
  tool_result: 'tool returned',
  validation_error: 'output rejected',
}

/** Tool calls are the grounding evidence, so they are summarised in prose
 * rather than left as raw JSON an operator has to parse. */
function eventSummary(event: AgentEvent): string {
  const payload = (event.payload ?? {}) as Record<string, any>
  if (event.event_type === 'tool_call') {
    const args = payload.args ? JSON.stringify(payload.args) : '{}'
    return `${payload.tool}(${args})`
  }
  if (event.event_type === 'tool_result') {
    const result = payload.result ?? {}
    if (Array.isArray(result.policies)) {
      const topics = result.policies.map((p: any) => p.topic).join(', ') || 'none'
      const missing = (result.topics_without_policy ?? []).join(', ')
      return `${result.policies.length} policy row(s): ${topics}${
        missing ? ` · no policy for: ${missing}` : ''
      }`
    }
    if ('found' in result) {
      return result.found
        ? `reservation for ${result.guest?.name} at ${result.property?.name}`
        : 'reservation not found'
    }
    return JSON.stringify(result).slice(0, 160)
  }
  if (event.event_type === 'validation_error') return String(payload.error ?? '')
  return ''
}

function RunCard({ run }: { run: AgentRunTrace }) {
  const [open, setOpen] = useState(run.status === 'failed')
  const isDeterministic = run.model_mode === 'deterministic'

  return (
    <li className={`run run-${run.status}`}>
      <button className="run-head" onClick={() => setOpen(!open)}>
        <span className="run-seq">{run.sequence}</span>
        <strong>{run.agent_name.replace(/_/g, ' ')}</strong>
        <span className={`chip ${run.status === 'failed' ? 'tone-danger' : 'tone-ok'}`}>
          {run.status}
        </span>
        <span className="muted">
          {isDeterministic ? 'deterministic rules' : `model: ${run.model_mode}`}
        </span>
        <span className="run-toggle">{open ? '−' : '+'}</span>
      </button>

      {open && (
        <div className="run-body">
          {run.error && <p className="state state-error">{run.error}</p>}

          {run.events.length > 0 && (
            <ol className="event-list">
              {run.events.map((event, i) => (
                <li key={i}>
                  <span className={`event-tag event-${event.event_type}`}>
                    {EVENT_LABEL[event.event_type]}
                  </span>
                  <span className="event-summary">{eventSummary(event)}</span>
                </li>
              ))}
            </ol>
          )}

          {run.output && (
            <>
              <h4>Output</h4>
              <pre>{JSON.stringify(run.output, null, 2)}</pre>
            </>
          )}
        </div>
      )}
    </li>
  )
}

export function TracePanel({ caseId, refreshKey }: { caseId: string; refreshKey: number }) {
  const [runs, setRuns] = useState<AgentRunTrace[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setRuns(null)
    let active = true
    const load = async () => {
      try {
        const rows = await getTrace(caseId)
        if (active) {
          setRuns(rows)
          setError(null)
        }
      } catch (e) {
        if (active) setError(e instanceof ApiError ? e.message : 'Cannot load the trace')
      }
    }
    load()
    const timer = setInterval(load, 3000)
    return () => {
      active = false
      clearInterval(timer)
    }
  }, [caseId, refreshKey])

  return (
    <section className="panel">
      <header className="panel-head">
        <h2>Agent & tool trace</h2>
      </header>
      {error && <p className="state state-error">{error}</p>}
      {!runs && !error && <p className="state">Loading trace…</p>}
      {runs?.length === 0 && (
        <p className="state">No agent has run for this case yet.</p>
      )}
      <ul className="run-list">{runs?.map((run) => <RunCard key={run.id} run={run} />)}</ul>
    </section>
  )
}
