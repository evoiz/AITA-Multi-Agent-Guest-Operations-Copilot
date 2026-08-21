import { useState } from 'react'
import { useI18n } from '../i18n'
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

  return (
    <div className="cases-grid">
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
      {selectedId ? (
        <CaseDetailView
          key={selectedId}
          caseId={selectedId}
          canDecide={canDecide}
          onChanged={refresh}
        />
      ) : (
        <EmptyState>{m.app.selectCase}</EmptyState>
      )}
    </div>
  )
}
