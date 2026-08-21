import { useEffect, useRef, useState } from 'react'
import {
  ApiError,
  chat,
  streamChat,
  type ChatMessage,
  type ChatResponse,
} from '../api/client'

/**
 * A chat surface over the API, in both modes.
 *
 * Streaming keeps the in-flight assistant turn in `draft` rather than pushing
 * a placeholder into `messages` and rewriting it on every token: the
 * conversation stays the record of completed turns, so an aborted or failed
 * stream leaves no half-written message behind to be replayed on the next
 * request.
 */
export function ChatPanel() {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [draft, setDraft] = useState('')
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [streaming, setStreaming] = useState(true)
  const [meta, setMeta] = useState<ChatResponse | null>(null)

  const abortRef = useRef<AbortController | null>(null)
  const scrollRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    // Bind to a local first: `scrollRef.current?.scrollTo(...)` narrows the
    // receiver but not a second read of the same mutable ref inside the
    // arguments, which `strictNullChecks` rejects.
    const node = scrollRef.current
    if (node) node.scrollTo({ top: node.scrollHeight })
  }, [messages, draft])

  // Abort an in-flight stream if the component goes away mid-reply.
  useEffect(() => () => abortRef.current?.abort(), [])

  async function send() {
    const content = input.trim()
    if (!content || busy) return

    const history = [...messages, { role: 'user', content } as ChatMessage]
    setMessages(history)
    setInput('')
    setError(null)
    setBusy(true)
    setDraft('')

    try {
      if (streaming) {
        const controller = new AbortController()
        abortRef.current = controller
        let text = ''
        for await (const frame of streamChat({ messages: history }, controller.signal)) {
          if (frame.done) {
            setMeta(frame.response)
            if (frame.response && !frame.response.text && text === '') {
              throw new Error('the model returned an empty reply')
            }
          } else {
            text += frame.text
            setDraft(text)
          }
        }
        setMessages([...history, { role: 'assistant', content: text }])
      } else {
        const response = await chat({ messages: history })
        setMeta(response)
        setMessages([...history, { role: 'assistant', content: response.text }])
      }
    } catch (caught) {
      // Surface the API's signal code — it is the stable contract, and it
      // distinguishes "not configured" from "rate limited" for the reader.
      setError(
        caught instanceof ApiError
          ? `${caught.signal}: ${caught.message}`
          : caught instanceof Error
            ? caught.message
            : String(caught),
      )
    } finally {
      abortRef.current = null
      setDraft('')
      setBusy(false)
    }
  }

  return (
    <section className="panel">
      <header className="panel-head">
        <label className="toggle">
          <input
            type="checkbox"
            checked={streaming}
            onChange={(event) => setStreaming(event.target.checked)}
            disabled={busy}
          />
          Stream tokens
        </label>
        {meta && (
          <span className="meta">
            {meta.provider} · {meta.model} · {meta.usage.input_tokens} in /{' '}
            {meta.usage.output_tokens} out
          </span>
        )}
      </header>

      <div className="transcript" ref={scrollRef}>
        {messages.length === 0 && !draft && (
          <p className="empty">Ask something to start the conversation.</p>
        )}
        {messages.map((message, index) => (
          <article key={index} className={`turn turn-${message.role}`}>
            <span className="role">{message.role}</span>
            <p>{message.content}</p>
          </article>
        ))}
        {draft && (
          <article className="turn turn-assistant">
            <span className="role">assistant</span>
            <p>
              {draft}
              <span className="caret" />
            </p>
          </article>
        )}
      </div>

      {error && <p className="error">{error}</p>}

      <form
        className="composer"
        onSubmit={(event) => {
          event.preventDefault()
          void send()
        }}
      >
        <textarea
          value={input}
          onChange={(event) => setInput(event.target.value)}
          onKeyDown={(event) => {
            // Enter sends, Shift+Enter writes a newline.
            if (event.key === 'Enter' && !event.shiftKey) {
              event.preventDefault()
              void send()
            }
          }}
          placeholder="Message…"
          rows={2}
          disabled={busy}
        />
        <button type="submit" disabled={busy || !input.trim()}>
          {busy ? 'Thinking…' : 'Send'}
        </button>
      </form>
    </section>
  )
}
