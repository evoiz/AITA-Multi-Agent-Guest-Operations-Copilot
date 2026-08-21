import type { CaseStatus, RiskLevel } from '../api/client'

export type Tone = 'ok' | 'wait' | 'danger' | 'neutral'

const STATUS_TONE: Record<CaseStatus, Tone> = {
  received: 'neutral',
  processing: 'neutral',
  awaiting_approval: 'wait',
  escalated: 'wait',
  escalated_urgent: 'danger',
  approved: 'ok',
  rejected: 'neutral',
  sent_simulated: 'ok',
  failed: 'danger',
  timed_out: 'danger',
}

const RISK_TONE: Record<RiskLevel, Tone> = {
  low: 'neutral',
  normal: 'neutral',
  high: 'wait',
  critical: 'danger',
}

export const statusTone = (status: string): Tone =>
  STATUS_TONE[status as CaseStatus] ?? 'neutral'

export const riskTone = (risk: string): Tone =>
  RISK_TONE[risk as RiskLevel] ?? 'neutral'

export function Badge({ tone, children }: { tone: Tone; children: React.ReactNode }) {
  return <span className={`badge badge--${tone}`}>{children}</span>
}
