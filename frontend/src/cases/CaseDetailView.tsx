import { useCallback } from 'react'
import {
  getCase,
  TERMINAL_STATUSES,
  ACTIVE_STATUSES,
  type CaseDetail,
} from '../api/client'
import { usePolling } from '../hooks/usePolling'
import {
  useI18n,
  caseStatusLabel,
  riskLabel,
  intentLabel,
  channelLabel,
  decisionActionLabel,
  type Messages,
} from '../i18n'
import { Badge, statusTone, riskTone } from '../ui/Badge'
import { ErrorNote } from '../ui/ErrorNote'
import { DecisionPanel } from './DecisionPanel'
import { TracePanel } from './TracePanel'

type StepState = 'done' | 'current' | 'off' | 'danger'
interface Step {
  key: string
  label: string
  note?: string
  state: StepState
}

/**
 * The case's actual path through the pipeline: received → drafting →
 * review → decision → closed. The lit segment is where the case has been;
 * the escalation branch shows in the review step's note.
 */
function buildJourney(m: Messages, detail: CaseDetail): Step[] {
  const s = detail.status
  const steps: Step[] = [
    { key: 'received', label: m.journey.received, state: 'off' },
    { key: 'drafting', label: m.journey.drafting, state: 'off' },
    { key: 'review', label: m.journey.review, state: 'off' },
    { key: 'decision', label: m.journey.decision, state: 'off' },
    { key: 'closed', label: m.journey.closed, state: 'off' },
  ]
  const [received, drafting, review, decision, closed] = steps

  const reviewNote = () => {
    if (s === 'escalated_urgent') {
      review.note = m.journey.reviewUrgent
      review.state = 'danger'
    } else if (s === 'escalated') {
      review.note = m.journey.reviewEscalated
    } else {
      review.note = m.journey.reviewCleared
    }
  }
  const lastAction = detail.escalation?.decisions?.[0]?.action

  switch (s) {
    case 'received':
      received.state = 'current'
      break
    case 'processing':
      received.state = 'done'
      drafting.state = 'current'
      break
    case 'awaiting_approval':
    case 'escalated':
    case 'escalated_urgent':
      received.state = drafting.state = 'done'
      review.state = 'done'
      reviewNote()
      decision.state = 'current'
      decision.note = m.journey.decisionWaiting
      break
    case 'approved':
      received.state = drafting.state = review.state = 'done'
      decision.state = 'done'
      decision.note = lastAction
        ? decisionActionLabel(m, lastAction)
        : m.journey.decisionApproved
      closed.state = 'current'
      break
    case 'rejected':
      received.state = drafting.state = review.state = 'done'
      decision.state = 'done'
      decision.note = m.journey.decisionRejected
      closed.state = 'done'
      closed.note = m.journey.closedRejected
      break
    case 'sent_simulated':
      received.state = drafting.state = review.state = decision.state = 'done'
      decision.note = lastAction
        ? decisionActionLabel(m, lastAction)
        : m.journey.decisionApproved
      closed.state = 'done'
      closed.note = m.journey.closedSent
      break
    case 'timed_out':
      received.state = drafting.state = review.state = 'done'
      decision.state = 'danger'
      decision.note = m.journey.closedTimedOut
      break
    case 'failed':
      received.state = 'done'
      closed.state = 'danger'
      closed.note = m.journey.closedFailed
      break
  }
  return steps
}

export function CaseDetailView({
  caseId,
  canDecide,
  onChanged,
}: {
  caseId: string
  canDecide: boolean
  onChanged: () => void
}) {
  const { m, formatDate, formatDateTime } = useI18n()

  const fetcher = useCallback(() => getCase(caseId), [caseId])
  // Poll until nothing can change without a human decision; a terminal
  // status stops the schedule (reload() after a decision restarts it).
  const { data, error, loading, reload } = usePolling(fetcher, 2000, {
    stopWhen: (d) => TERMINAL_STATUSES.has(d.status),
  })

  if (loading && !data) return <p className="muted">{m.detail.loading}</p>
  if (error && !data) return <ErrorNote error={error} />
  if (!data) return null

  const journey = buildJourney(m, data)
  const decisions = data.escalation?.decisions ?? []

  return (
    <div className="detail-grid">
      <aside className="journey">
        {journey.map((step) => (
          <div key={step.key} className={`journey-step is-${step.state}`}>
            <span className="journey-node" aria-hidden="true" />
            <div className="journey-body">
              <span className="journey-label">{step.label}</span>
              {step.note && <span className="journey-note">{step.note}</span>}
            </div>
          </div>
        ))}
      </aside>

      <div className="stack">
        <section className="card">
          <div className="spread">
            <h2 className="card-title">{m.detail.guestMessage}</h2>
            <span className="cluster">
              <Badge tone={statusTone(data.status)}>
                {caseStatusLabel(m, data.status)}
              </Badge>
              <Badge tone={riskTone(data.risk_level)}>
                {riskLabel(m, data.risk_level)}
              </Badge>
            </span>
          </div>
          <blockquote className="quote" dir="auto">
            {data.body}
          </blockquote>
          <dl className="facts">
            <div>
              <dt>{m.detail.guest}</dt>
              <dd dir="auto">{data.reservation.guest_name}</dd>
            </div>
            <div>
              <dt>{m.detail.property}</dt>
              <dd dir="auto">{data.property.name}</dd>
            </div>
            <div>
              <dt>{m.detail.stay}</dt>
              <dd>
                {formatDate(data.reservation.check_in)} –{' '}
                {formatDate(data.reservation.check_out)}
              </dd>
            </div>
            <div>
              <dt>{m.detail.intent}</dt>
              <dd>
                {data.intent
                  ? `${intentLabel(m, data.intent)} · ${channelLabel(m, data.channel)}`
                  : m.detail.notClassified}
              </dd>
            </div>
          </dl>
        </section>

        <section className="card">
          <h2 className="card-title">{m.detail.proposedResponse}</h2>
          {data.proposed_response ? (
            <div className="response-block" dir="auto">
              {data.proposed_response}
            </div>
          ) : (
            <p className="muted">
              {ACTIVE_STATUSES.has(data.status)
                ? m.detail.drafting
                : m.detail.noResponse}
            </p>
          )}

          {data.escalation?.reason && (
            <div style={{ marginBlockStart: 'var(--space-3)' }}>
              <h3 className="muted">{m.detail.escalationReason}</h3>
              <p dir="auto">{data.escalation.reason}</p>
            </div>
          )}

          {decisions.length > 0 && (
            <div style={{ marginBlockStart: 'var(--space-3)' }}>
              <h3 className="muted">{m.detail.decisionLog}</h3>
              <ul className="stack--tight" style={{ paddingInlineStart: 'var(--space-4)' }}>
                {decisions.map((d, i) => (
                  <li key={i}>
                    {m.detail.decisionEntry(
                      decisionActionLabel(m, d.action),
                      d.decided_by,
                    )}
                    {d.decided_at ? ` · ${formatDateTime(d.decided_at)}` : ''}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {data.outbound && (
            <p className="success-note" style={{ marginBlockStart: 'var(--space-3)' }}>
              {m.detail.sent} · {m.detail.sentAt(formatDateTime(data.outbound.sent_at))}
            </p>
          )}
        </section>

        <DecisionPanel
          detail={data}
          canDecide={canDecide}
          onDecided={() => {
            reload()
            onChanged()
          }}
        />

        <TracePanel caseId={caseId} active={ACTIVE_STATUSES.has(data.status)} />
      </div>
    </div>
  )
}
