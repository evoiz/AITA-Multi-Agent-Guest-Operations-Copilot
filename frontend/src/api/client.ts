/**
 * The only module that knows the API exists.
 *
 * Components import these functions and the types below; nothing else does its
 * own `fetch`. That keeps the wire shape in one place.
 *
 * `VITE_API_BASE_URL` is empty by default, meaning same-origin — the Vite dev
 * server and nginx both proxy the API paths, so there is no CORS to configure.
 */
const BASE = import.meta.env.VITE_API_BASE_URL ?? ''

export type CaseStatus =
  | 'received'
  | 'processing'
  | 'awaiting_approval'
  | 'escalated'
  | 'escalated_urgent'
  | 'approved'
  | 'rejected'
  | 'sent_simulated'
  | 'failed'
  | 'timed_out'

export type RiskLevel = 'low' | 'normal' | 'high' | 'critical'

export interface HealthResponse {
  signal: string
  status: string
  app_version: string
  model_mode: string
  agent_model: string
  temporal_connected: boolean
}

export interface CaseSummary {
  id: string
  reservation_id: string
  guest_name: string
  channel: string
  body: string
  intent: string | null
  risk_level: RiskLevel
  status: CaseStatus
  proposed_response: string | null
  workflow_id: string | null
  created_at: string | null
  updated_at: string | null
}

export interface ApprovalDecision {
  action: string
  edited_response: string | null
  decided_by: string
  decided_at: string | null
}

export interface CaseDetail extends CaseSummary {
  reservation: {
    id: string
    guest_name: string
    guest_email: string
    check_in: string | null
    check_out: string | null
    status: string
  }
  property: { id: string; name: string; address: string }
  escalation: {
    id: string
    reason: string
    risk_level: RiskLevel
    status: string
    decisions: ApprovalDecision[]
  } | null
  outbound: { body: string; sent_at: string | null } | null
}

export interface AgentEvent {
  event_type:
    | 'llm_call'
    | 'llm_response'
    | 'tool_call'
    | 'tool_result'
    | 'validation_error'
  payload: Record<string, unknown> | null
  created_at: string | null
}

export interface AgentRunTrace {
  id: string
  agent_name: string
  sequence: number
  status: 'running' | 'succeeded' | 'failed'
  model_mode: string
  input: Record<string, unknown> | null
  output: Record<string, unknown> | null
  error: string | null
  started_at: string | null
  finished_at: string | null
  events: AgentEvent[]
}

export interface ReservationOption {
  id: string
  guest_name: string
  property_name: string
  check_in: string | null
  check_out: string | null
  status: string
}

export interface CreateCaseResponse {
  case_id: string
  status: CaseStatus
  deduplicated: boolean
  workflow_id: string | null
}

/** A failure the API described with a signal — rendered, not thrown away. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly signal: string,
    message: string,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

const IDENTITY_KEY = 'aita.operatorEmail'

/**
 * Who the dashboard is acting as.
 *
 * Sent on every request as `X-User-Email`. The server resolves it against the
 * `users` table — this identifies an operator, it does not authenticate one
 * (see src/routes/dependencies.py). It is what makes an approval attributable
 * to a person instead of to a hardcoded string.
 */
let operatorEmail: string | null = localStorage.getItem(IDENTITY_KEY)

export const getOperatorEmail = () => operatorEmail

export function setOperatorEmail(email: string | null): void {
  operatorEmail = email
  if (email) localStorage.setItem(IDENTITY_KEY, email)
  else localStorage.removeItem(IDENTITY_KEY)
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(operatorEmail ? { 'X-User-Email': operatorEmail } : {}),
      ...(init?.headers ?? {}),
    },
  })
  if (!response.ok) throw await toApiError(response)
  // 204 No Content: nothing to parse.
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

async function toApiError(response: Response): Promise<ApiError> {
  let signal = 'HTTP_ERROR'
  let detail = response.statusText
  try {
    const body = await response.json()
    signal = body.signal ?? signal
    // FastAPI validation errors arrive as a `detail` array.
    detail = Array.isArray(body.detail)
      ? body.detail.map((d: { msg: string }) => d.msg).join('; ')
      : (body.detail ?? detail)
  } catch {
    /* a non-JSON error body: keep the status text */
  }
  return new ApiError(response.status, signal, detail)
}

export const health = () => request<HealthResponse>('/health')

export const listCases = (status?: string) =>
  request<CaseSummary[]>(
    `/api/cases${status ? `?status=${encodeURIComponent(status)}` : ''}`,
  )

export const getCase = (id: string) => request<CaseDetail>(`/api/cases/${id}`)

export const getTrace = (id: string) =>
  request<AgentRunTrace[]>(`/api/cases/${id}/trace`)

export const listReservations = () =>
  request<ReservationOption[]>('/api/reservations')

export const createCase = (body: {
  reservation_id: string
  message: string
  channel?: string
  client_dedup_key?: string
}) =>
  request<CreateCaseResponse>('/api/cases', {
    method: 'POST',
    body: JSON.stringify(body),
  })

export const decide = (
  id: string,
  // No `decided_by`: the server takes it from the identity header.
  body: { action: 'approve' | 'edit' | 'reject'; edited_response?: string },
) =>
  request<{ case_id: string; action: string; accepted: boolean; detail: string }>(
    `/api/cases/${id}/decision`,
    { method: 'POST', body: JSON.stringify(body) },
  )


// ------------------------------------------------------------------- admin

export type UserRole = 'viewer' | 'operator' | 'admin'

export interface Operator {
  id: string
  email: string
  display_name: string
  role: UserRole
  is_active: boolean
  created_at: string | null
}

export interface Company {
  id: string
  name: string
}

export interface PropertyRecord {
  id: string
  company_id: string
  name: string
  address: string
  timezone: string
  policy_count: number
}

export interface PolicyRecord {
  id: string
  property_id: string
  topic: string
  title: string
  content: string
  structured_value: Record<string, unknown> | null
  requires_manager_approval: boolean
}

export interface ReservationRecord {
  id: string
  property_id: string
  property_name: string
  guest_name: string
  guest_email: string
  check_in: string | null
  check_out: string | null
  status: string
}

const admin = '/api/admin'

export const listCompanies = () => request<Company[]>(`${admin}/companies`)
export const createCompany = (body: { name: string }) =>
  request<Company>(`${admin}/companies`, { method: 'POST', body: JSON.stringify(body) })

export const listProperties = () => request<PropertyRecord[]>(`${admin}/properties`)
export const createProperty = (body: {
  company_id: string
  name: string
  address?: string
  timezone?: string
}) =>
  request<PropertyRecord>(`${admin}/properties`, {
    method: 'POST',
    body: JSON.stringify(body),
  })

export const listPolicies = (propertyId: string) =>
  request<PolicyRecord[]>(`${admin}/properties/${propertyId}/policies`)
export const createPolicy = (body: {
  property_id: string
  topic: string
  title: string
  content?: string
  structured_value?: Record<string, unknown> | null
  requires_manager_approval?: boolean
}) =>
  request<PolicyRecord>(`${admin}/policies`, { method: 'POST', body: JSON.stringify(body) })
export const updatePolicy = (id: string, body: Partial<Omit<PolicyRecord, 'id' | 'property_id'>>) =>
  request<PolicyRecord>(`${admin}/policies/${id}`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })
export const deletePolicy = (id: string) =>
  request<void>(`${admin}/policies/${id}`, { method: 'DELETE' })

export const listAdminReservations = () =>
  request<ReservationRecord[]>(`${admin}/reservations`)
export const createReservation = (body: {
  property_id: string
  guest_name: string
  guest_email?: string
  check_in: string
  check_out: string
}) =>
  request<ReservationRecord>(`${admin}/reservations`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
export const cancelReservation = (id: string) =>
  request<ReservationRecord>(`${admin}/reservations/${id}`, {
    method: 'PATCH',
    body: JSON.stringify({ status: 'cancelled' }),
  })

export const listUsers = (activeOnly = false) =>
  request<Operator[]>(`${admin}/users${activeOnly ? '?active_only=true' : ''}`)
export const createUser = (body: {
  email: string
  display_name?: string
  role: UserRole
}) => request<Operator>(`${admin}/users`, { method: 'POST', body: JSON.stringify(body) })
export const updateUser = (
  id: string,
  body: { role?: UserRole; is_active?: boolean; display_name?: string },
) => request<Operator>(`${admin}/users/${id}`, { method: 'PATCH', body: JSON.stringify(body) })
