import { useState, type FormEvent } from 'react'
import { login, type Operator } from '../api/client'
import { useI18n } from '../i18n'
import { LanguageSwitcher } from '../app/LanguageSwitcher'
import { Field } from '../ui/Field'
import { ErrorNote } from '../ui/ErrorNote'

export function LoginView({ onSignedIn }: { onSignedIn: (user: Operator) => void }) {
  const { m } = useI18n()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      onSignedIn(await login(email.trim(), password))
    } catch (e) {
      setError(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="login-wrap">
      <form className="login-card" onSubmit={submit}>
        <div className="login-brand">
          <span className="brand-mark" aria-hidden="true" />
          <span>{m.app.name}</span>
        </div>
        <p className="login-sub">{m.app.tagline}</p>

        <Field label={m.auth.email}>
          {(id, describedBy) => (
            <input
              id={id}
              aria-describedby={describedBy}
              className="input"
              dir="ltr"
              type="email"
              autoComplete="username"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          )}
        </Field>

        <Field label={m.auth.password}>
          {(id, describedBy) => (
            <input
              id={id}
              aria-describedby={describedBy}
              className="input"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          )}
        </Field>

        <ErrorNote error={error} />

        <button type="submit" className="btn btn--primary" disabled={busy}>
          {busy ? m.auth.signingIn : m.auth.signIn}
        </button>

        <div className="login-lang">
          <LanguageSwitcher />
        </div>
      </form>
    </div>
  )
}
