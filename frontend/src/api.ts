import { useEffect, useState } from 'react'

export type Connection =
  | { state: 'checking' | 'offline' }
  | { state: 'connected' | 'degraded'; version: string }

export interface Model {
  id: number
  original_filename: string
  format: string
  size_bytes: number
}

export function useConnection(): Connection {
  const [connection, setConnection] = useState<Connection>({ state: 'checking' })

  useEffect(() => {
    const controller = new AbortController()
    let timer: number

    async function check() {
      try {
        const response = await fetch('/api/health', {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(4000)]),
          cache: 'no-store',
        })
        const health = await response.json()
        if (controller.signal.aborted) return
        if (typeof health.version === 'string' && response.ok && health.status === 'ok') {
          setConnection({ state: 'connected', version: health.version })
        } else if (typeof health.version === 'string' && response.status === 503 && health.status === 'degraded') {
          setConnection({ state: 'degraded', version: health.version })
        } else {
          setConnection({ state: 'offline' })
        }
      } catch {
        if (!controller.signal.aborted) setConnection({ state: 'offline' })
      } finally {
        if (!controller.signal.aborted) timer = window.setTimeout(check, 5000)
      }
    }

    void check()
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [])

  return connection
}

export async function fetchModels(signal: AbortSignal): Promise<Model[]> {
  const response = await fetch('/api/models', { signal, cache: 'no-store' })
  if (!response.ok) throw new Error('Catalog unavailable')
  return response.json()
}
