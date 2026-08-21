import { useState } from 'react'
import type { AgentRunTrace } from '../api/client'
import {
  useI18n,
  agentLabel,
  eventLabel,
  modelModeLabel,
  runStatusLabel,
} from '../i18n'
import { Badge, type Tone } from '../ui/Badge'

const RUN_TONE: Record<AgentRunTrace['status'], Tone> = {
  running: 'neutral',
  succeeded: 'ok',
  failed: 'danger',
}

export function TraceRun({ run }: { run: AgentRunTrace }) {
  const { m, formatTime } = useI18n()
  // Failed runs open themselves: that is the one a person needs to read.
  const [open, setOpen] = useState(run.status === 'failed')

  return (
    <div className="trace-run">
      <button
        type="button"
        className="trace-head"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        <span className="trace-seq code">{run.sequence}</span>
        <span className="trace-agent">{agentLabel(m, run.agent_name)}</span>
        <Badge tone={RUN_TONE[run.status]}>{runStatusLabel(m, run.status)}</Badge>
        <span className="muted" style={{ marginInlineStart: 'auto' }}>
          {modelModeLabel(m, run.model_mode)}
        </span>
        <span className="muted" aria-hidden="true">
          {open ? '−' : '+'}
        </span>
      </button>

      {open && (
        <div className="trace-body">
          {run.events.map((event, i) => (
            <div key={i} className="event-row">
              <span className="event-time">{formatTime(event.created_at)}</span>
              <span>{eventLabel(m, event.event_type)}</span>
            </div>
          ))}
          {run.error && <p className="error-note code">{run.error}</p>}
          {run.output && (
            <details>
              <summary className="muted" style={{ cursor: 'pointer' }}>
                {m.trace.output}
              </summary>
              <pre className="trace-json code">
                {JSON.stringify(run.output, null, 2)}
              </pre>
            </details>
          )}
        </div>
      )}
    </div>
  )
}
