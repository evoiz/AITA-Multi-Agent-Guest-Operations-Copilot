/**
 * The only module that knows the API exists.
 *
 * Components import these functions and the types below; nothing else does its
 * own `fetch`. That keeps the wire shape in one place, mirroring the way the
 * backend keeps vendor SDKs inside `src/stores/*/providers/`.
 *
 * `VITE_API_BASE_URL` is empty by default, meaning same-origin — the Vite dev
 * server and nginx both proxy the API paths, so there is no CORS to configure.
 * Set it only when the frontend is deployed somewhere the API is not.
 */
const BASE = import.meta.env.VITE_API_BASE_URL ?? ''

export type Role = 'user' | 'assistant' | 'system'

export interface ChatMessage {
  role: Role
  content: string
}

export interface ChatRequest {
  messages: ChatMessage[]
  system?: string | null
  max_tokens?: number | null
  temperature?: number | null
}

export interface ChatUsage {
  input_tokens: number
  output_tokens: number
}

export interface ChatResponse {
  text: string
  data: Record<string, unknown> | null
  finish_reason: string | null
  model: string | null
  provider: string | null
  usage: ChatUsage
}

export interface HealthResponse {
  signal: string
  status: string
  app_version: string
  llm_provider: string
}

/** The API's error envelope: `{ signal, detail }` with a stable signal code. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly signal: string,
    detail: string,
  ) {
    super(detail || signal)
    this.name = 'ApiError'
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!response.ok) throw await toApiError(response)
  return (await response.json()) as T
}

async function toApiError(response: Response): Promise<ApiError> {
  let signal = 'INTERNAL_ERROR'
  let detail = response.statusText
  try {
    const body = await response.json()
    signal = body.signal ?? signal
    detail = body.detail ?? body.message ?? detail
  } catch {
    // A proxy or gateway error will not be JSON; the status still is.
  }
  return new ApiError(response.status, signal, detail)
}

export function health(): Promise<HealthResponse> {
  return request<HealthResponse>('/health')
}

export function chat(payload: ChatRequest): Promise<ChatResponse> {
  return request<ChatResponse>('/chat', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

/** One frame of `POST /chat/stream`: a text delta, or the final response. */
export type StreamFrame =
  | { done: false; text: string }
  | { done: true; response: ChatResponse | null }

/**
 * Stream a reply.
 *
 * `EventSource` cannot issue a POST or send a body, so server-sent events are
 * read off `fetch` manually. The buffer matters: a chunk boundary lands
 * wherever the network puts it, so a frame can arrive split in half and the
 * remainder must be carried into the next read.
 */
export async function* streamChat(
  payload: ChatRequest,
  signal?: AbortSignal,
): AsyncGenerator<StreamFrame> {
  const response = await fetch(`${BASE}/chat/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  })
  if (!response.ok) throw await toApiError(response)
  if (!response.body) throw new Error('the browser returned no response body')

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })

      let boundary = buffer.indexOf('\n\n')
      while (boundary !== -1) {
        const frame = buffer.slice(0, boundary)
        buffer = buffer.slice(boundary + 2)
        const payloadLine = frame
          .split('\n')
          .find((line) => line.startsWith('data: '))
        if (payloadLine) {
          yield JSON.parse(payloadLine.slice(6)) as StreamFrame
        }
        boundary = buffer.indexOf('\n\n')
      }
    }
  } finally {
    reader.releaseLock()
  }
}
