import { useCallback, useState } from 'react'
import { health as fetchHealth, type Operator } from '../api/client'
import { usePolling } from '../hooks/usePolling'
import { useI18n, roleLabel } from '../i18n'
import { HealthChips } from './HealthChips'
import { LanguageSwitcher } from './LanguageSwitcher'
import { CasesView } from '../cases/CasesView'
import { AdminView } from '../admin/AdminView'

type Tab = 'cases' | 'setup'

export function AppShell({
  user,
  expiresAt,
  onSignOut,
}: {
  user: Operator
  expiresAt: string
  onSignOut: () => void
}) {
  const { m, formatTime } = useI18n()
  const [tab, setTab] = useState<Tab>('cases')

  const healthFetcher = useCallback(() => fetchHealth(), [])
  const healthState = usePolling(healthFetcher, 15000)

  const isAdmin = user.role === 'admin'
  const canDecide = user.role === 'operator' || isAdmin
  const automationDown = Boolean(
    healthState.data && !healthState.data.temporal_connected,
  )

  return (
    <div className="shell">
      <header className="shell-header">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true" />
          <span>{m.app.name}</span>
        </div>
        <div className="header-meta">
          <HealthChips
            health={healthState.data}
            unreachable={Boolean(healthState.error)}
          />
          <LanguageSwitcher />
          <div className="identity">
            <span className="identity-name">
              {user.display_name || user.email}
            </span>
            <span className="identity-role">{roleLabel(m, user.role)}</span>
          </div>
          <button type="button" className="btn btn--ghost" onClick={onSignOut}>
            {m.app.signOut}
          </button>
        </div>
      </header>

      <nav className="tabs" role="tablist">
        <button
          type="button"
          role="tab"
          className="tab"
          aria-selected={tab === 'cases'}
          onClick={() => setTab('cases')}
        >
          {m.app.tabCases}
        </button>
        {isAdmin && (
          <button
            type="button"
            role="tab"
            className="tab"
            aria-selected={tab === 'setup'}
            onClick={() => setTab('setup')}
          >
            {m.app.tabSetup}
          </button>
        )}
        {expiresAt && (
          <span className="tab-note">
            {m.app.sessionUntil(formatTime(expiresAt))}
          </span>
        )}
      </nav>

      {automationDown && (
        <div className="banner banner--danger" role="status">
          {m.health.automationDownBanner}
        </div>
      )}

      <main className="shell-main">
        {tab === 'setup' && isAdmin ? (
          <AdminView />
        ) : (
          <CasesView canDecide={canDecide} automationDown={automationDown} />
        )}
      </main>
    </div>
  )
}
