import { useState, type FormEvent } from 'react'
import { setUserPassword } from '../api/client'
import { useI18n } from '../i18n'
import { Field } from '../ui/Field'
import { ErrorNote } from '../ui/ErrorNote'

/** Inline password form, shown in place inside the member's row. */
export function SetPasswordForm({
  userId,
  onDone,
  onCancel,
}: {
  userId: string
  onDone: () => void
  onCancel: () => void
}) {
  const { m } = useI18n()
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await setUserPassword(userId, password)
      onDone()
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="inline-form form-grid" onSubmit={submit}>
      <Field label={m.admin.newPassword} hint={m.admin.newPasswordHint}>
        {(id, describedBy) => (
          <input
            id={id}
            aria-describedby={describedBy}
            className="input"
            type="password"
            autoComplete="new-password"
            required
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        )}
      </Field>
      <div className="form-actions">
        <button type="submit" className="btn btn--primary" disabled={busy}>
          {m.admin.save}
        </button>
        <button
          type="button"
          className="btn btn--ghost"
          disabled={busy}
          onClick={onCancel}
        >
          {m.decision.cancel}
        </button>
      </div>
      <ErrorNote error={error} />
    </form>
  )
}
