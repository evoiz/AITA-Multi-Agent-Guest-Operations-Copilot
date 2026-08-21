import { useState } from 'react'
import { ApiError, decide, type CaseDetail } from '../api/client'

const DECIDABLE = new Set(['awaiting_approval', 'escalated', 'escalated_urgent'])

/** Approve / edit / reject. Approving also triggers the SIMULATED send inside
 * the workflow — nothing is ever delivered to a real guest. */
export function DecisionPanel({
  detail,
  canDecide,
  onDecided,
}: {
  detail: CaseDetail
  canDecide: boolean
  onDecided: () => void
}) {
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState(detail.proposed_response ?? '')
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)

  const decidable = DECIDABLE.has(detail.status) && canDecide

  const submit = async (action: 'approve' | 'edit' | 'reject') => {
    setBusy(action)
    setError(null)
    setNote(null)
    try {
      const result = await decide(detail.id, {
        action,
        edited_response: action === 'edit' ? text : undefined,
      })
      setNote(`${result.detail}. The workflow is applying it now.`)
      setEditing(false)
      onDecided()
    } catch (e) {
      setError(e instanceof ApiError ? `${e.signal}: ${e.message}` : 'Request failed')
    } finally {
      setBusy(null)
    }
  }

  if (!decidable) {
    return (
      <section className="panel">
        <header className="panel-head">
          <h2>Decision</h2>
        </header>
        <p className="state">
          {!canDecide && DECIDABLE.has(detail.status)
            ? 'This case is waiting for a decision, but your role is read-only. An operator or administrator has to settle it.'
            : detail.status === 'sent_simulated'
            ? 'This response was approved and the send was simulated. No further action.'
            : detail.status === 'rejected'
              ? 'This response was rejected. No message was sent.'
              : detail.status === 'failed' || detail.status === 'timed_out'
                ? `The workflow ended as "${detail.status.replace('_', ' ')}". Re-ingest the message to try again.`
                : 'The agents are still working on this case.'}
        </p>
      </section>
    )
  }

  return (
    <section className="panel">
      <header className="panel-head">
        <h2>Decision</h2>
        <span className="muted">nothing is sent to a real guest</span>
      </header>

      {editing ? (
        <>
          <textarea
            className="editor"
            value={text}
            onChange={(e) => setText(e.target.value)}
            rows={6}
          />
          <div className="actions">
            <button
              className="btn btn-primary"
              disabled={busy !== null || text.trim().length === 0}
              onClick={() => submit('edit')}
            >
              {busy === 'edit' ? 'Saving…' : 'Save & approve'}
            </button>
            <button className="btn" disabled={busy !== null} onClick={() => setEditing(false)}>
              Cancel
            </button>
          </div>
        </>
      ) : (
        <div className="actions">
          <button
            className="btn btn-primary"
            disabled={busy !== null || !detail.proposed_response}
            onClick={() => submit('approve')}
          >
            {busy === 'approve' ? 'Approving…' : 'Approve & simulate send'}
          </button>
          <button className="btn" disabled={busy !== null} onClick={() => setEditing(true)}>
            Edit
          </button>
          <button
            className="btn btn-danger"
            disabled={busy !== null}
            onClick={() => submit('reject')}
          >
            {busy === 'reject' ? 'Rejecting…' : 'Reject'}
          </button>
        </div>
      )}

      {note && <p className="state state-ok">{note}</p>}
      {error && <p className="state state-error">{error}</p>}
    </section>
  )
}
