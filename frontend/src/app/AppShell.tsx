import { useCallback, useEffect, useState } from 'react'
import { health as fetchHealth, type Operator } from '../api/client'
import { usePolling } from '../hooks/usePolling'
import { BREAKPOINT, useMediaQuery } from '../hooks/useMediaQuery'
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
  // On a phone the header's right-hand cluster collapses behind a toggle;
  // above the breakpoint it is always laid out inline and the flag is moot.
  const isPhone = useMediaQuery(BREAKPOINT.phone)
  const [menuOpen, setMenuOpen] = useState(false)
  // Widening the window must not leave the panel latched open, or the
  // desktop header would keep the `is-open` styling it has no rules for.
  useEffect(() => {
    if (!isPhone) setMenuOpen(false)
  }, [isPhone])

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
        <button
          type="button"
          className="btn btn--ghost header-toggle"
          aria-expanded={menuOpen}
          aria-controls="header-meta"
          onClick={() => setMenuOpen((open) => !open)}
        >
          <span aria-hidden="true">☰</span>
          {m.app.menu}
        </button>
        <div
          id="header-meta"
          className={`header-meta ${menuOpen ? 'is-open' : ''}`}
        >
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
