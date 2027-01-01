import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api'

/** Load JSON from the API with loading/error state; `reload` refetches. */
export function useApi<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(!!path)
  const ctrl = useRef<AbortController | null>(null)

  const load = useCallback(async (quiet = false) => {
    if (!path) return
    ctrl.current?.abort()
    const c = new AbortController()
    ctrl.current = c
    if (!quiet) setLoading(true)
    setError(null)
    try {
      const d = await api<T>(path, { signal: c.signal })
      if (!c.signal.aborted) setData(d)
    } catch (e) {
      if ((e as Error).name !== 'AbortError') setError((e as Error).message)
    } finally {
      if (!c.signal.aborted) setLoading(false)
    }
  }, [path])

  useEffect(() => { load(); return () => ctrl.current?.abort() }, [load])
  return { data, setData, error, loading, reload: load }
}

export function useDebounced<T>(value: T, ms = 350) {
  const [v, setV] = useState(value)
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t) }, [value, ms])
  return v
}
