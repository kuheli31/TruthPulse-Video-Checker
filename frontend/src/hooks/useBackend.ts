import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'
import type { Health } from '../api/types'

export type BackendState = 'connecting' | 'waking' | 'online' | 'degraded' | 'offline'

/** Checks the server on load and keeps retrying while a free host wakes from sleep. */
export function useBackend() {
  const [state, setState] = useState<BackendState>('connecting')
  const [health, setHealth] = useState<Health | null>(null)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let cancelled = false
    const controller = new AbortController()
    const slow = setTimeout(() => !cancelled && setState('waking'), 3000)
    const started = Date.now()

    async function check() {
      while (!cancelled) {
        try {
          const result = await api.health(controller.signal)
          if (cancelled) return
          clearTimeout(slow)
          setHealth(result)
          setState(result.status === 'ok' ? 'online' : 'degraded')
          return
        } catch {
          if (cancelled) return
          if (Date.now() - started > 120_000) {
            setState('offline')
            return
          }
          await new Promise((resolve) => setTimeout(resolve, 3000))
        }
      }
    }
    setState('connecting')
    void check()
    return () => {
      cancelled = true
      clearTimeout(slow)
      controller.abort()
    }
  }, [attempt])

  return { state, health, retry: useCallback(() => setAttempt((n) => n + 1), []) }
}
