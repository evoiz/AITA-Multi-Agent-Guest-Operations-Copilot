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

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
  })
  if (!response.ok) throw await toApiError(response)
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
  body: { action: 'approve' | 'edit' | 'reject'; edited_response?: string; decided_by?: string },
) =>
  request<{ case_id: string; action: string; accepted: boolean; detail: string }>(
    `/api/cases/${id}/decision`,
    { method: 'POST', body: JSON.stringify(body) },
  )
