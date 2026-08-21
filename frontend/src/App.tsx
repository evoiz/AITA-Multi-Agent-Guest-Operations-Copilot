import { useCallback, useEffect, useState } from 'react'
import {
  getToken,
  health,
  logout,
  me,
  setUnauthenticatedHandler,
  type HealthResponse,
  type Operator,
} from './api/client'
import { AdminPanel } from './components/AdminPanel'
import { CaseList } from './components/CaseList'
import { CaseDetailView } from './components/CaseDetail'
import { LoginView } from './components/LoginView'
import { NewCaseForm } from './components/NewCaseForm'

type View = 'cases' | 'admin'

export default function App() {
  const [user, setUser] = useState<Operator | null>(null)
  const [restoring, setRestoring] = useState(Boolean(getToken()))
  const [expiresAt, setExpiresAt] = useState<string | null>(null)
  const [status, setStatus] = useState<HealthResponse | null>(null)
  const [offline, setOffline] = useState(false)
  const [view, setView] = useState<View>('cases')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  // Bumping this re-runs the list's fetch: after ingesting, deciding, or
  // changing reference data, the operator should not wait for a poll tick.
  const [refreshKey, setRefreshKey] = useState(0)

  const signOut = useCallback(() => {
    logout()
    setUser(null)
    setSelectedId(null)
    setView('cases')
  }, [])

  // One place reacts to a rejected token, so a session that ends mid-request
  // returns the operator to the login screen instead of showing errors.
  useEffect(() => {
    setUnauthenticatedHandler(() => {
      setUser(null)
      setSelectedId(null)
    })
    return () => setUnauthenticatedHandler(null)
  }, [])

  // Restore a session on load. `/api/auth/me` answers from the current user
  // row, so someone whose role changed since signing in gets the right
  // controls without having to sign in again.
  useEffect(() => {
    if (!getToken()) return
    me()
      .then((session) => {
        setUser(session.user)
        setExpiresAt(session.expires_at)
      })
      .catch(() => setUser(null))
      .finally(() => setRestoring(false))
  }, [])

  useEffect(() => {
    if (!user) return
    health().then(setStatus).catch(() => setOffline(true))
  }, [user])

  const refresh = () => setRefreshKey((k) => k + 1)

  if (restoring) {
    return (
      <main className="login">
        <p className="state">Restoring your session…</p>
      </main>
    )
  }

  if (!user) {
    return (
      <LoginView
        onSignedIn={(signedIn) => {
          setUser(signedIn)
          setRestoring(false)
        }}
      />
    )
  }

  const isAdmin = user.role === 'admin'
  const canDecide = user.role === 'operator' || isAdmin

  return (
    <main className="app">
      <header className="app-head">
        <h1>AITA Guest Ops Copilot</h1>
        <div className="badges">
          <span className="chip tone-ready" title={user.email}>
            {user.display_name || user.email} · {user.role}
          </span>
          {status && (
            <>
              <span className={`chip ${status.model_mode === 'live' ? 'tone-ok' : 'tone-wait'}`}>
                model: {status.agent_model}
              </span>
              <span
                className={`chip ${status.temporal_connected ? 'tone-ok' : 'tone-danger'}`}
                title={
                  status.temporal_connected
                    ? 'Temporal is reachable'
                    : 'Temporal is down — new cases cannot start until it is back'
                }
              >
                temporal: {status.temporal_connected ? 'connected' : 'down'}
              </span>
            </>
          )}
          {offline && <span className="chip tone-danger">API unreachable</span>}
          <button className="btn btn-small" onClick={signOut}>
            Sign out
          </button>
        </div>
      </header>

      <nav className="tabs">
        <button
          className={`tab ${view === 'cases' ? 'is-active' : ''}`}
          onClick={() => setView('cases')}
        >
          Cases
        </button>
        {/* Hidden rather than shown-and-refused: an operator has no use for a
            tab every action inside would reject. */}
        {isAdmin && (
          <button
            className={`tab ${view === 'admin' ? 'is-active' : ''}`}
            onClick={() => setView('admin')}
          >
            Onboarding
          </button>
        )}
        {expiresAt && (
          <span className="tab-note muted">
            session until {new Date(expiresAt).toLocaleTimeString()}
          </span>
        )}
      </nav>

      {status && !status.temporal_connected && (
        <p className="state state-error">
          Temporal is not running, so new cases cannot be started. Run{' '}
          <code>make temporal</code> and <code>make worker</code>.
        </p>
      )}

      {view === 'admin' && isAdmin ? (
        <AdminPanel onDataChanged={refresh} />
      ) : (
        <>
          {canDecide ? (
            <NewCaseForm
              key={refreshKey}
              onCreated={(id) => {
                setSelectedId(id)
                refresh()
              }}
            />
          ) : (
            <p className="state">
              You have read-only access. You can review every case and its full
              agent trace, but not file or settle one.
            </p>
          )}

          <div className="layout">
            <CaseList
              selectedId={selectedId}
              onSelect={setSelectedId}
              refreshKey={refreshKey}
            />
            <div className="detail-column">
              {selectedId ? (
                <CaseDetailView
                  caseId={selectedId}
                  canDecide={canDecide}
                  onChanged={refresh}
                />
              ) : (
                <p className="state">
                  Select a case to see its context, response and trace.
                </p>
              )}
            </div>
          </div>
        </>
      )}
    </main>
  )
}
