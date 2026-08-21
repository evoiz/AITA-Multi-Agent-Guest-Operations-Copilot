import type { CaseStatus, RiskLevel } from '../api/client'

/** Status and risk drive colour, so an operator can triage the list at a
 * glance without reading every row. */
const STATUS_TONE: Record<CaseStatus, string> = {
  received: 'tone-wait',
  processing: 'tone-wait',
  awaiting_approval: 'tone-ready',
  escalated: 'tone-warn',
  escalated_urgent: 'tone-danger',
  approved: 'tone-ok',
  rejected: 'tone-muted',
  sent_simulated: 'tone-ok',
  failed: 'tone-danger',
  timed_out: 'tone-danger',
}

const RISK_TONE: Record<RiskLevel, string> = {
  low: 'tone-muted',
  normal: 'tone-wait',
  high: 'tone-warn',
  critical: 'tone-danger',
}

const label = (value: string) => value.replace(/_/g, ' ')

export function StatusBadge({ status }: { status: CaseStatus }) {
  return <span className={`chip ${STATUS_TONE[status] ?? 'tone-muted'}`}>{label(status)}</span>
}

export function RiskBadge({ risk }: { risk: RiskLevel }) {
  return <span className={`chip ${RISK_TONE[risk] ?? 'tone-muted'}`}>risk: {risk}</span>
}
