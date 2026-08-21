import { useState } from 'react'
import {
  decide,
  TERMINAL_STATUSES,
  type CaseDetail,
  type CaseStatus,
} from '../api/client'
import { useI18n } from '../i18n'
import { Field } from '../ui/Field'
import { ErrorNote } from '../ui/ErrorNote'

const APPROVABLE: ReadonlySet<CaseStatus> = new Set([
  'awaiting_approval',
  'escalated',
  'escalated_urgent',
])

export function DecisionPanel({
  detail,
  canDecide,
  onDecided,
}: {
  detail: CaseDetail
  canDecide: boolean
  onDecided: () => void
}) {
  const { m } = useI18n()
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState<'approve' | 'edit' | 'reject' | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [applied, setApplied] = useState(false)

  const decidable = APPROVABLE.has(detail.status)

  // A settled case explains itself instead of showing dead buttons.
  if (!decidable) {
    const note =
      detail.status === 'sent_simulated' || detail.status === 'approved'
        ? m.decision.doneApproved
        : detail.status === 'rejected'
          ? m.decision.doneRejected
          : TERMINAL_STATUSES.has(detail.status)
            ? m.decision.ended
            : m.decision.inProgress
    return (
      <section className="card">
        <h2 className="card-title">{m.decision.title}</h2>
        <p className="muted">{note}</p>
      </section>
    )
  }

  if (!canDecide) {
    return (
      <section className="card">
        <h2 className="card-title">{m.decision.title}</h2>
        <p className="muted">{m.decision.readOnly}</p>
      </section>
    )
  }

  const run = async (
    action: 'approve' | 'edit' | 'reject',
    edited?: string,
  ) => {
    setBusy(action)
    setError(null)
    try {
      await decide(detail.id, {
        action,
        ...(edited !== undefined ? { edited_response: edited } : {}),
      })
      setApplied(true)
      setEditing(false)
      onDecided()
    } catch (e) {
      setError(e)
    } finally {
      setBusy(null)
    }
  }

  return (
    <section className="card stack stack--tight">
      <h2 className="card-title">{m.decision.title}</h2>

      {editing ? (
        <>
          <Field label={m.decision.editLabel}>
            {(id) => (
              <textarea
                id={id}
                className="input"
                dir="auto"
                rows={6}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
              />
            )}
          </Field>
          <div className="form-actions">
            <button
              type="button"
              className="btn btn--primary"
              disabled={busy !== null || !draft.trim()}
              onClick={() => run('edit', draft.trim())}
            >
              {busy === 'edit' ? m.decision.saving : m.decision.saveApprove}
            </button>
            <button
              type="button"
              className="btn btn--ghost"
              disabled={busy !== null}
              onClick={() => setEditing(false)}
            >
              {m.decision.cancel}
            </button>
          </div>
        </>
      ) : (
        <div className="form-actions">
          <button
            type="button"
            className="btn btn--primary"
            disabled={busy !== null || !detail.proposed_response}
            onClick={() => run('approve')}
          >
            {busy === 'approve' ? m.decision.approving : m.decision.approve}
          </button>
          <button
            type="button"
            className="btn"
            disabled={busy !== null}
            onClick={() => {
              setDraft(detail.proposed_response ?? '')
              setEditing(true)
            }}
          >
            {m.decision.edit}
          </button>
          <button
            type="button"
            className="btn btn--danger"
            disabled={busy !== null}
            onClick={() => run('reject')}
          >
            {busy === 'reject' ? m.decision.rejecting : m.decision.reject}
          </button>
        </div>
      )}

      <ErrorNote error={error} />
      {applied && <p className="success-note">{m.decision.applied}</p>}
    </section>
  )
}
