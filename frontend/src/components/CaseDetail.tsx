import { useEffect, useState } from 'react'
import { ApiError, getCase, type CaseDetail as Detail } from '../api/client'
import { DecisionPanel } from './DecisionPanel'
import { TracePanel } from './TracePanel'
import { RiskBadge, StatusBadge } from './StatusBadge'

const IN_FLIGHT = new Set(['received', 'processing'])

const date = (value: string | null) =>
  value ? new Date(value).toLocaleString() : '—'

export function CaseDetailView({
  caseId,
  canDecide,
  onChanged,
}: {
  caseId: string
  canDecide: boolean
  onChanged: () => void
}) {
  const [detail, setDetail] = useState<Detail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [refreshKey, setRefreshKey] = useState(0)

  useEffect(() => {
    setDetail(null)
    setError(null)
    let active = true
    let timer: number | undefined

    const load = async () => {
      try {
        const next = await getCase(caseId)
        if (!active) return
        setDetail(next)
        setError(null)
        // Poll only while the workflow is still working: a settled case does
        // not need to be re-fetched every two seconds.
        if (IN_FLIGHT.has(next.status)) timer = window.setTimeout(load, 2000)
      } catch (e) {
        if (active) setError(e instanceof ApiError ? e.message : 'Cannot load the case')
      }
    }
    load()
    return () => {
      active = false
      if (timer) window.clearTimeout(timer)
    }
  }, [caseId, refreshKey])

  const reload = () => {
    setRefreshKey((k) => k + 1)
    onChanged()
  }

  if (error) return <p className="state state-error">{error}</p>
  if (!detail) return <p className="state">Loading case…</p>

  return (
    <div className="detail">
      <section className="panel">
        <header className="panel-head">
          <h2>Guest message</h2>
          <div className="badges">
            <StatusBadge status={detail.status} />
            <RiskBadge risk={detail.risk_level} />
          </div>
        </header>
        <blockquote className="guest-message">{detail.body}</blockquote>
        <dl className="facts">
          <div>
            <dt>Guest</dt>
            <dd>
              {detail.reservation.guest_name}
              <br />
              <span className="muted">{detail.reservation.guest_email}</span>
            </dd>
          </div>
          <div>
            <dt>Property</dt>
            <dd>
              {detail.property.name}
              <br />
              <span className="muted">{detail.property.address}</span>
            </dd>
          </div>
          <div>
            <dt>Stay</dt>
            <dd>
              {date(detail.reservation.check_in)} →<br />
              {date(detail.reservation.check_out)}
            </dd>
          </div>
          <div>
            <dt>Intent / channel</dt>
            <dd>
              {detail.intent ?? 'not classified yet'}
              <br />
              <span className="muted">{detail.channel}</span>
            </dd>
          </div>
        </dl>
      </section>

      <section className="panel">
        <header className="panel-head">
          <h2>Proposed response</h2>
        </header>
        {detail.proposed_response ? (
          <p className="proposed">{detail.proposed_response}</p>
        ) : IN_FLIGHT.has(detail.status) ? (
          <p className="state">The agents are drafting a response…</p>
        ) : (
          <p className="state">No response was drafted for this case.</p>
        )}

        {detail.escalation && (
          <div className="escalation">
            <h4>Escalation reason</h4>
            <p>{detail.escalation.reason}</p>
            {detail.escalation.decisions.length > 0 && (
              <ul className="decision-log">
                {detail.escalation.decisions.map((d, i) => (
                  <li key={i}>
                    <strong>{d.action}</strong> by {d.decided_by} · {date(d.decided_at)}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {detail.outbound && (
          <div className="outbound">
            <h4>Simulated send · {date(detail.outbound.sent_at)}</h4>
            <p>{detail.outbound.body}</p>
            <p className="muted">
              Recorded in simulated_outbound_messages. No real guest was contacted.
            </p>
          </div>
        )}
      </section>

      <DecisionPanel detail={detail} canDecide={canDecide} onDecided={reload} />
      <TracePanel caseId={caseId} refreshKey={refreshKey} />
    </div>
  )
}
