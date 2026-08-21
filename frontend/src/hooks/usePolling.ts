import { useCallback, useEffect, useRef, useState } from 'react'

export interface PollingState<T> {
  data: T | null
  error: unknown
  loading: boolean
  reload: () => void
}

export interface PollingOptions<T> {
  /** While false, the hook fetches once (so a state flip is never missed
   * between ticks) and does not schedule further fetches. */
  enabled?: boolean
  /** Called with each result; returning true stops the schedule until the
   * fetcher changes or reload() is called. */
  stopWhen?: (data: T) => boolean
}

/**
 * Fetch immediately, then keep fetching on an interval.
 *
 * Stale responses are dropped by generation counting, which also makes the
 * hook safe under StrictMode's double mount.
 */
export function usePolling<T>(
  fetcher: () => Promise<T>,
  intervalMs: number,
  options: PollingOptions<T> = {},
): PollingState<T> {
  const { enabled = true, stopWhen } = options
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [loading, setLoading] = useState(true)
  const [reloadKey, setReloadKey] = useState(0)
  const generation = useRef(0)
  // The latest predicate without restarting the schedule when it changes.
  const stopWhenRef = useRef(stopWhen)
  stopWhenRef.current = stopWhen

  const reload = useCallback(() => setReloadKey((k) => k + 1), [])

  useEffect(() => {
    const gen = ++generation.current
    let timer: number | undefined

    const tick = async () => {
      let stop = !enabled
      try {
        const result = await fetcher()
        if (generation.current !== gen) return
        setData(result)
        setError(null)
        if (stopWhenRef.current?.(result)) stop = true
      } catch (e) {
        if (generation.current !== gen) return
        setError(e)
      } finally {
        if (generation.current === gen) setLoading(false)
      }
      if (generation.current === gen && !stop) {
        timer = window.setTimeout(tick, intervalMs)
      }
    }

    void tick()
    return () => {
      generation.current++
      if (timer !== undefined) window.clearTimeout(timer)
    }
  }, [fetcher, intervalMs, enabled, reloadKey])

  return { data, error, loading, reload }
}
