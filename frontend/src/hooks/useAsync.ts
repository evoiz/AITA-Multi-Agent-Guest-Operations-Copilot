import { useCallback, useEffect, useRef, useState } from 'react'

export interface AsyncState<T> {
  data: T | null
  error: unknown
  loading: boolean
  reload: () => void
}

/** One-shot load with manual reload; stale responses are dropped. */
export function useAsync<T>(fetcher: () => Promise<T>): AsyncState<T> {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [loading, setLoading] = useState(true)
  const [reloadKey, setReloadKey] = useState(0)
  const generation = useRef(0)

  const reload = useCallback(() => setReloadKey((k) => k + 1), [])

  useEffect(() => {
    const gen = ++generation.current
    setLoading(true)
    fetcher()
      .then((result) => {
        if (generation.current !== gen) return
        setData(result)
        setError(null)
      })
      .catch((e) => {
        if (generation.current !== gen) return
        setError(e)
      })
      .finally(() => {
        if (generation.current === gen) setLoading(false)
      })
    return () => {
      generation.current++
    }
  }, [fetcher, reloadKey])

  return { data, error, loading, reload }
}
