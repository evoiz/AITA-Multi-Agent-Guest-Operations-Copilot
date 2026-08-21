import type { CaseSummary } from '../api/client'
import { useI18n, caseStatusLabel, intentLabel, channelLabel } from '../i18n'
import { Badge, statusTone } from '../ui/Badge'

export function CaseListItem({
  item,
  selected,
  onSelect,
}: {
  item: CaseSummary
  selected: boolean
  onSelect: () => void
}) {
  const { m, formatDateTime } = useI18n()
  const riskClass =
    item.risk_level === 'critical'
      ? 'risk-critical'
      : item.risk_level === 'high'
        ? 'risk-high'
        : ''

  return (
    <button
      type="button"
      className={`case-item ${riskClass} ${selected ? 'is-selected' : ''}`}
      onClick={onSelect}
      aria-pressed={selected}
    >
      <span className="case-item-head">
        <span className="case-item-name" dir="auto">
          {item.guest_name}
        </span>
        <Badge tone={statusTone(item.status)}>
          {caseStatusLabel(m, item.status)}
        </Badge>
      </span>
      <span className="excerpt" dir="auto">
        {item.body}
      </span>
      <span className="meta-row">
        {item.intent && <span>{intentLabel(m, item.intent)}</span>}
        <span>{channelLabel(m, item.channel)}</span>
        {item.created_at && <span>{formatDateTime(item.created_at)}</span>}
      </span>
    </button>
  )
}
