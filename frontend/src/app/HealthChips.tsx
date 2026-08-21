import type { HealthResponse } from '../api/client'
import { useI18n } from '../i18n'

/**
 * Service health in product terms: how replies are drafted, and whether the
 * automation that runs cases is reachable. Internal mode names never appear.
 */
export function HealthChips({
  health,
  unreachable,
}: {
  health: HealthResponse | null
  unreachable: boolean
}) {
  const { m } = useI18n()

  if (unreachable) {
    return <span className="chip chip--danger">{m.health.apiUnreachable}</span>
  }
  if (!health) return null

  return (
    <>
      {health.model_mode === 'live' ? (
        <span className="chip chip--ok" title={m.health.aiLiveHint}>
          {m.health.aiLive}
        </span>
      ) : (
        <span className="chip" title={m.health.demoModeHint}>
          {m.health.demoMode}
        </span>
      )}
      {health.temporal_connected ? (
        <span className="chip chip--ok">{m.health.automationOk}</span>
      ) : (
        <span className="chip chip--danger">{m.health.automationDown}</span>
      )}
    </>
  )
}
