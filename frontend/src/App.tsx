import { useEffect, useState } from 'react'
import { health, type HealthResponse } from './api/client'
import { AdminPanel } from './components/AdminPanel'
import { CaseList } from './components/CaseList'
import { CaseDetailView } from './components/CaseDetail'
import { NewCaseForm } from './components/NewCaseForm'
import { UserSwitcher } from './components/UserSwitcher'

type View = 'cases' | 'admin'

export default function App() {
  const [status, setStatus] = useState<HealthResponse | null>(null)
  const [offline, setOffline] = useState(false)
  const [view, setView] = useState<View>('cases')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  // Bumping this re-runs the list's fetch: after ingesting, deciding, or
  // changing reference data, the operator should not wait for a poll tick.
  const [refreshKey, setRefreshKey] = useState(0)

  useEffect(() => {
    health().then(setStatus).catch(() => setOffline(true))
  }, [])

  const refresh = () => setRefreshKey((k) => k + 1)

  return (
    <main className="app">
      <header className="app-head">
        <h1>AITA Guest Ops Copilot</h1>
        <div className="badges">
          <UserSwitcher onChange={refresh} />
          {offline ? (
            <span className="chip tone-danger">API unreachable</span>
          ) : status ? (
            <>
              <span className="chip tone-muted">v{status.app_version}</span>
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
          ) : (
            <span className="chip tone-muted">checking…</span>
          )}
        </div>
      </header>

      <nav className="tabs">
        <button
          className={`tab ${view === 'cases' ? 'is-active' : ''}`}
          onClick={() => setView('cases')}
        >
          Cases
        </button>
        <button
          className={`tab ${view === 'admin' ? 'is-active' : ''}`}
          onClick={() => setView('admin')}
        >
          Onboarding
        </button>
      </nav>

      {offline && (
        <p className="state state-error">
          The API is not answering. Start it with <code>make api</code>, then reload.
        </p>
      )}

      {!offline && status && !status.temporal_connected && (
        <p className="state state-error">
          Temporal is not running, so new cases cannot be started. Run{' '}
          <code>make temporal</code> and <code>make worker</code>.
        </p>
      )}

      {view === 'admin' ? (
        <AdminPanel onDataChanged={refresh} />
      ) : (
        <>
          <NewCaseForm
            key={refreshKey}
            onCreated={(id) => {
              setSelectedId(id)
              refresh()
            }}
          />

          <div className="layout">
            <CaseList
              selectedId={selectedId}
              onSelect={setSelectedId}
              refreshKey={refreshKey}
            />
            <div className="detail-column">
              {selectedId ? (
                <CaseDetailView caseId={selectedId} onChanged={refresh} />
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
