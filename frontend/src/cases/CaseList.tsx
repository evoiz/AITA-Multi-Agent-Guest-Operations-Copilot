import { useCallback, useEffect, useState } from 'react'
import { listCases, type CaseStatus } from '../api/client'
import { usePolling } from '../hooks/usePolling'
import { useI18n, caseStatusLabel } from '../i18n'
import { CaseListItem } from './CaseListItem'
import { ErrorNote } from '../ui/ErrorNote'
import { EmptyState } from '../ui/EmptyState'

const FILTERS: (CaseStatus | '')[] = [
  '',
  'awaiting_approval',
  'escalated',
  'escalated_urgent',
  'sent_simulated',
  'rejected',
  'failed',
]

export function CaseList({
  selectedId,
  onSelect,
  refreshKey,
}: {
  selectedId: string | null
  onSelect: (id: string) => void
  refreshKey: number
}) {
  const { m } = useI18n()
  const [filter, setFilter] = useState<CaseStatus | ''>('')

  const fetcher = useCallback(() => listCases(filter || undefined), [filter])
  const { data, error, loading, reload } = usePolling(fetcher, 3000)

  useEffect(() => {
    if (refreshKey > 0) reload()
  }, [refreshKey, reload])

  return (
    <section className="stack stack--tight" aria-label={m.cases.queueTitle}>
      <div className="spread">
        <h2 className="card-title">{m.cases.queueTitle}</h2>
        <select
          className="input"
          style={{ inlineSize: 'auto' }}
          aria-label={m.cases.filterLabel}
          value={filter}
          onChange={(e) => setFilter(e.target.value as CaseStatus | '')}
        >
          {FILTERS.map((f) => (
            <option key={f} value={f}>
              {f === '' ? m.cases.filterAll : caseStatusLabel(m, f)}
            </option>
          ))}
        </select>
      </div>

      <ErrorNote error={error} />
      {loading && !data && <p className="muted">{m.cases.loading}</p>}

      {data && data.length === 0 && (
        <EmptyState>{filter ? m.cases.emptyFiltered : m.cases.emptyAll}</EmptyState>
      )}

      {data && data.length > 0 && (
        <div className="case-list">
          {data.map((c) => (
            <CaseListItem
              key={c.id}
              item={c}
              selected={c.id === selectedId}
              onSelect={() => onSelect(c.id)}
            />
          ))}
        </div>
      )}
    </section>
  )
}
