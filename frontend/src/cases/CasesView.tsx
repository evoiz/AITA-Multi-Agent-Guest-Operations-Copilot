import { useState } from 'react'
import { useI18n } from '../i18n'
import { BREAKPOINT, useMediaQuery } from '../hooks/useMediaQuery'
import { CaseComposer } from './CaseComposer'
import { CaseList } from './CaseList'
import { CaseDetailView } from './CaseDetailView'
import { EmptyState } from '../ui/EmptyState'

export function CasesView({
  canDecide,
  automationDown,
}: {
  canDecide: boolean
  automationDown: boolean
}) {
  const { m } = useI18n()
  const [selectedId, setSelectedId] = useState<string | null>(null)
  // Bumped after an ingest or a decision so the list refetches immediately
  // instead of waiting for the next poll tick.
  const [refreshKey, setRefreshKey] = useState(0)
  const refresh = () => setRefreshKey((k) => k + 1)

  // Narrow enough that the two columns have stacked: showing both panes
  // would bury the detail under a full queue, so the two become steps —
  // queue, then detail with a way back.
  const stacked = useMediaQuery(BREAKPOINT.casesStack)
  const showQueue = !stacked || !selectedId
  const showDetail = !stacked || Boolean(selectedId)

  return (
    <div className="cases-grid">
      {showQueue && (
        <div className="stack">
          {canDecide && (
            <CaseComposer
              disabled={automationDown}
              onCreated={(caseId) => {
                setSelectedId(caseId)
                refresh()
              }}
            />
          )}
          {!canDecide && <p className="muted">{m.app.readOnlyNote}</p>}
          <CaseList
            selectedId={selectedId}
            onSelect={setSelectedId}
            refreshKey={refreshKey}
          />
        </div>
      )}
      {showDetail &&
        (selectedId ? (
          <div className="stack">
            {stacked && (
              <button
                type="button"
                className="btn btn--ghost detail-back"
                onClick={() => setSelectedId(null)}
              >
                <span className="icon-back" aria-hidden="true">←</span>
                {m.cases.backToList}
              </button>
            )}
            <CaseDetailView
              key={selectedId}
              caseId={selectedId}
              canDecide={canDecide}
              onChanged={refresh}
            />
          </div>
        ) : (
          <EmptyState>{m.app.selectCase}</EmptyState>
        ))}
    </div>
  )
}
