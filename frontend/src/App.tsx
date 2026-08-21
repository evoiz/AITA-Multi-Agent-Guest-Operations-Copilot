import { useCallback, useEffect, useState } from 'react'
import {
  getToken,
  logout,
  me,
  setUnauthenticatedHandler,
  type Operator,
} from './api/client'
import { useI18n } from './i18n'
import { LoginView } from './auth/LoginView'
import { AppShell } from './app/AppShell'

type Session = { user: Operator; expiresAt: string } | null

/**
 * Session boundary only: restores the session from a stored token, drops to
 * the login view on any 401, and hands a signed-in user to the shell.
 */
export function App() {
  const { m } = useI18n()
  const [session, setSession] = useState<Session>(null)
  const [restoring, setRestoring] = useState(() => Boolean(getToken()))

  useEffect(() => {
    setUnauthenticatedHandler(() => setSession(null))
    return () => setUnauthenticatedHandler(null)
  }, [])

  useEffect(() => {
    if (!getToken()) return
    let cancelled = false
    me()
      .then((s) => {
        if (!cancelled) setSession({ user: s.user, expiresAt: s.expires_at })
      })
      .catch(() => {
        /* the 401 handler has already cleared the session */
      })
      .finally(() => {
        if (!cancelled) setRestoring(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  const handleSignedIn = useCallback((user: Operator) => {
    // expires_at arrives with the /me call; until then show no session end.
    setSession({ user, expiresAt: '' })
    me()
      .then((s) => setSession({ user: s.user, expiresAt: s.expires_at }))
      .catch(() => {
        /* keep the login-provided user; the shell works without expiry */
      })
  }, [])

  const handleSignOut = useCallback(() => {
    logout()
    setSession(null)
  }, [])

  if (restoring) {
    return (
      <div className="login-wrap">
        <p className="muted">{m.app.restoring}</p>
      </div>
    )
  }

  if (!session) return <LoginView onSignedIn={handleSignedIn} />

  return (
    <AppShell
      user={session.user}
      expiresAt={session.expiresAt}
      onSignOut={handleSignOut}
    />
  )
}
