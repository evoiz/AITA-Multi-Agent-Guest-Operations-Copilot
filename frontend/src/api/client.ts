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

export type Channel = 'app' | 'email' | 'sms' | 'whatsapp'

export type Intent =
  | 'wifi'
  | 'early_check_in'
  | 'late_check_out'
  | 'amenity'
  | 'emergency'
  | 'payment'
  | 'complaint'
  | 'other'

/** Mirrors TERMINAL_STATUSES in src/enums/case_status.py — nothing changes
 * after these, so pollers stop. */
export const TERMINAL_STATUSES: ReadonlySet<CaseStatus> = new Set([
  'sent_simulated',
  'rejected',
  'failed',
  'timed_out',
])

/** Statuses during which agents are still producing trace events. */
export const ACTIVE_STATUSES: ReadonlySet<CaseStatus> = new Set([
  'received',
  'processing',
  'approved',
])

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

const TOKEN_KEY = 'aita.accessToken'

/**
 * The access token, and what happens when it stops working.
 *
 * Kept in localStorage so a reload does not sign the operator out. That is a
 * deliberate trade: a token in localStorage is readable by any script that
 * gets injected into the page, which is why the production answer is an
 * httpOnly cookie issued by Supabase Auth. For a same-origin dashboard behind
 * a login this is the normal MVP choice, and the exposure is written down
 * rather than left implicit.
 */
let accessToken: string | null = localStorage.getItem(TOKEN_KEY)

/** Called when the server rejects our token, so the app can show the login
 * screen instead of a wall of failures. */
let onUnauthenticated: (() => void) | null = null

export const getToken = () => accessToken

export function setToken(token: string | null): void {
  accessToken = token
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

export function setUnauthenticatedHandler(handler: (() => void) | null): void {
  onUnauthenticated = handler
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      ...(init?.headers ?? {}),
    },
  })
  if (!response.ok) {
    const error = await toApiError(response)
    // An expired or revoked token is not a page-level error to render; it
    // means this session is over. Handle it once, here, rather than in every
    // component that happens to be mid-request.
    if (response.status === 401 && !path.startsWith('/api/auth/login')) {
      setToken(null)
      onUnauthenticated?.()
    }
    throw error
  }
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

export interface Operator {
  id: string
  email: string
  display_name: string
  role: UserRole
  is_active: boolean
  has_password: boolean
  created_at: string | null
}

export type UserRole = 'viewer' | 'operator' | 'admin'

export interface Session {
  user: Operator
  expires_at: string
}

export const health = () => request<HealthResponse>('/health')

export async function login(email: string, password: string): Promise<Operator> {
  const body = await request<{ access_token: string; user: Operator }>(
    '/api/auth/login',
    { method: 'POST', body: JSON.stringify({ email, password }) },
  )
  setToken(body.access_token)
  return body.user
}

export const me = () => request<Session>('/api/auth/me')

/** Signing out is discarding the token: it is stateless and short-lived, so
 * there is nothing for the server to invalidate. */
export function logout(): void {
  setToken(null)
}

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
  // No `decided_by`: the server resolves it from the bearer token.
  body: { action: 'approve' | 'edit' | 'reject'; edited_response?: string },
) =>
  request<{ case_id: string; action: string; accepted: boolean; detail: string }>(
    `/api/cases/${id}/decision`,
    { method: 'POST', body: JSON.stringify(body) },
  )


// ------------------------------------------------------------------- admin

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
  password?: string
}) => request<Operator>(`${admin}/users`, { method: 'POST', body: JSON.stringify(body) })

export const setUserPassword = (id: string, password: string) =>
  request<Operator>(`${admin}/users/${id}/password`, {
    method: 'PUT',
    body: JSON.stringify({ password }),
  })
export const updateUser = (
  id: string,
  body: { role?: UserRole; is_active?: boolean; display_name?: string },
) => request<Operator>(`${admin}/users/${id}`, { method: 'PATCH', body: JSON.stringify(body) })
