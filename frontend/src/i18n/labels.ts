import type { Messages } from './messages'

/**
 * Enum values become human labels through the catalog, never through string
 * surgery on the raw value. Unknown values (a backend addition this bundle
 * predates) fall back to the raw string — degrade, never crash.
 */
function fromMap(map: Record<string, string>, value: string | null | undefined): string {
  if (!value) return '—'
  return map[value] ?? value
}

export const caseStatusLabel = (m: Messages, v: string | null | undefined) =>
  fromMap(m.enums.caseStatus, v)

export const riskLabel = (m: Messages, v: string | null | undefined) =>
  fromMap(m.enums.riskLevel, v)

export const intentLabel = (m: Messages, v: string | null | undefined) =>
  fromMap(m.enums.intent, v)

export const channelLabel = (m: Messages, v: string | null | undefined) =>
  fromMap(m.enums.channel, v)

export const agentLabel = (m: Messages, v: string | null | undefined) =>
  fromMap(m.enums.agent, v)

export const eventLabel = (m: Messages, v: string | null | undefined) =>
  fromMap(m.enums.eventType, v)

export const modelModeLabel = (m: Messages, v: string | null | undefined) =>
  fromMap(m.enums.modelMode, v)

export const runStatusLabel = (m: Messages, v: string | null | undefined) =>
  fromMap(m.enums.runStatus, v)

export const reservationStatusLabel = (m: Messages, v: string | null | undefined) =>
  fromMap(m.enums.reservationStatus, v)

export const roleLabel = (m: Messages, v: string | null | undefined) =>
  fromMap(m.enums.role, v)

export const decisionActionLabel = (m: Messages, v: string | null | undefined) =>
  fromMap(m.enums.decisionAction, v)
