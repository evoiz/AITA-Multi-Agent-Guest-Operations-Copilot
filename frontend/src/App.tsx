import { useEffect, useState } from 'react'
import { health, type HealthResponse } from './api/client'
import { ChatPanel } from './components/ChatPanel'

export default function App() {
  const [status, setStatus] = useState<HealthResponse | null>(null)
  const [offline, setOffline] = useState(false)

  useEffect(() => {
    health().then(setStatus).catch(() => setOffline(true))
  }, [])

  return (
    <main className="app">
      <header className="app-head">
        <h1>AITA Guest Ops Copilot</h1>
        {/* The health probe doubles as a wiring check: if the proxy or the
            API is misconfigured, this says so before anyone sends a prompt. */}
        {offline ? (
          <span className="badge badge-down">API unreachable</span>
        ) : status ? (
          <span className="badge">
            v{status.app_version} · {status.llm_provider}
          </span>
        ) : (
          <span className="badge">checking…</span>
        )}
      </header>

      <ChatPanel />
    </main>
  )
}
