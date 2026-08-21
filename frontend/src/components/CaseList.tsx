import { useEffect, useState } from 'react'
import { ApiError, listCases, type CaseSummary } from '../api/client'
import { RiskBadge, StatusBadge } from './StatusBadge'

/** Polling, not websockets: a case takes seconds and the operator's window is
 * already open. Three seconds is frequent enough to feel live. */
const POLL_MS = 3000

const STATUS_FILTERS = [
  { value: '', label: 'All' },
  { value: 'awaiting_approval', label: 'Awaiting approval' },
  { value: 'escalated', label: 'Escalated' },
  { value: 'escalated_urgent', label: 'Urgent' },
  { value: 'sent_simulated', label: 'Sent' },
  { value: 'failed', label: 'Failed' },
]

interface Props {
  selectedId: string | null
  onSelect: (id: string) => void
  refreshKey: number
}

export function CaseList({ selectedId, onSelect, refreshKey }: Props) {
  const [cases, setCases] = useState<CaseSummary[] | null>(null)
  const [filter, setFilter] = useState('')
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    const load = async () => {
      try {
        const rows = await listCases(filter || undefined)
        if (active) {
          setCases(rows)
          setError(null)
        }
      } catch (e) {
        if (active) setError(e instanceof ApiError ? e.message : 'Cannot reach the API')
      }
    }
    load()
    const timer = setInterval(load, POLL_MS)
    return () => {
      active = false
      clearInterval(timer)
    }
  }, [filter, refreshKey])

  return (
    <section className="panel">
      <header className="panel-head">
        <h2>Cases</h2>
        <select value={filter} onChange={(e) => setFilter(e.target.value)}>
          {STATUS_FILTERS.map((f) => (
            <option key={f.value} value={f.value}>
              {f.label}
            </option>
          ))}
        </select>
      </header>

      {error && <p className="state state-error">{error}</p>}
      {!cases && !error && <p className="state">Loading cases…</p>}
      {cases?.length === 0 && (
        <p className="state">
          No cases {filter ? 'with this status' : 'yet'}. Send a guest message to
          start one.
        </p>
      )}

      <ul className="case-list">
        {cases?.map((c) => (
          <li key={c.id}>
            <button
              className={`case-row ${c.id === selectedId ? 'is-selected' : ''}`}
              onClick={() => onSelect(c.id)}
            >
              <div className="case-row-top">
                <strong>{c.guest_name}</strong>
                <StatusBadge status={c.status} />
              </div>
              <p className="case-row-body">{c.body}</p>
              <div className="case-row-meta">
                <RiskBadge risk={c.risk_level} />
                {c.intent && <span className="chip tone-muted">{c.intent}</span>}
                <span className="muted">{c.channel}</span>
              </div>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}
