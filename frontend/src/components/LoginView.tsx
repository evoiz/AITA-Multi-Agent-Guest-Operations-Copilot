import { useState } from 'react'
import { ApiError, login, type Operator } from '../api/client'

/**
 * The sign-in screen.
 *
 * One rule shapes the copy: the server refuses to say whether an email exists,
 * so this screen must not invent that distinction either. Every failure reads
 * the same, and the message says what to do next rather than apologising.
 */
export function LoginView({ onSignedIn }: { onSignedIn: (user: Operator) => void }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      onSignedIn(await login(email.trim(), password))
    } catch (e) {
      setError(
        e instanceof ApiError
          ? e.status === 401
            ? 'That email and password do not match. Check both and try again.'
            : e.message
          : 'The API is not answering. Check that it is running, then try again.',
      )
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="login">
      <form className="login-card" onSubmit={submit}>
        <h1>AITA Guest Ops</h1>
        <p className="muted">Sign in to work the guest queue.</p>

        <label>
          <span>Email</span>
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="username"
            autoFocus
            required
          />
        </label>

        <label>
          <span>Password</span>
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            required
          />
        </label>

        <button
          className="btn btn-primary"
          type="submit"
          disabled={busy || !email.trim() || !password}
        >
          {busy ? 'Signing in…' : 'Sign in'}
        </button>

        {error && <p className="state state-error">{error}</p>}

        <p className="muted login-note">
          Your role decides what you can do here: a viewer reads cases, an
          operator settles them, an administrator also manages properties,
          policies and people.
        </p>
      </form>
    </main>
  )
}
