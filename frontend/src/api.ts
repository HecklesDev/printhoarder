import { useEffect, useState } from 'react'

export type Connection =
  | { state: 'checking' | 'offline' }
  | { state: 'connected' | 'degraded'; version: string }

export interface Model {
  id: number
  original_filename: string
  current_filename: string
  format: string
  size_bytes: number
}

export class DuplicateStlError extends Error {
  readonly existingFilename: string

  constructor(existingFilename: string) {
    super('This STL is already in your Library.')
    this.existingFilename = existingFilename
  }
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

async function requestJson<T>(path: string, options: RequestInit, fallback: string): Promise<T> {
  const response = await fetch(path, options).catch(() => { throw new Error(fallback) })
  const body = await response.json().catch(() => null)
  const detail = body?.detail
  if (response.status === 409 && detail?.code === 'duplicate_stl' &&
      typeof detail.existing?.current_filename === 'string') {
    throw new DuplicateStlError(detail.existing.current_filename)
  }
  if (!response.ok || body === null) {
    throw new Error(typeof detail === 'string' ? detail : fallback)
  }
  return body
}

export function fetchModels(query: string, signal: AbortSignal): Promise<Model[]> {
  const params = new URLSearchParams({ q: query })
  return requestJson(`/api/models?${params}`, { signal, cache: 'no-store' }, 'Catalog unavailable.')
}

export async function fetchPreview(id: number, signal: AbortSignal): Promise<ArrayBuffer> {
  const response = await fetch(`/api/models/${id}/preview`, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]),
    cache: 'no-store',
  }).catch(() => { throw new Error('Could not load the stored STL.') })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'Could not load the stored STL.')
  }
  return response.arrayBuffer()
}

export function uploadModel(file: File): Promise<Model> {
  return requestJson('/api/models', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/octet-stream',
      'X-Filename': encodeURIComponent(file.name),
    },
    body: file,
  }, 'Import failed. Check your connection to the backend.')
}

export function renameModel(id: number, filename: string): Promise<Model> {
  return requestJson(`/api/models/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ filename }),
  }, 'Rename failed. Enter a valid STL filename and check your connection.')
}
