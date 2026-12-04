import { useEffect, useState } from 'react'

export const originalLibrary = 'original'
export const activeLibrary = new URLSearchParams(window.location.search).get('library') ?? originalLibrary

export function libraryUrl(path: string): string {
  if (activeLibrary === originalLibrary) return path
  const url = new URL(path, window.location.origin)
  url.searchParams.set('library', activeLibrary)
  return url.pathname + url.search
}

export function openLibrary(id: string) {
  const url = new URL(window.location.href)
  if (id === originalLibrary) url.searchParams.delete('library')
  else url.searchParams.set('library', id)
  url.hash = 'library'
  window.location.assign(url)
}

export type Connection =
  | { state: 'checking' | 'offline' }
  | { state: 'connected' | 'degraded'; version: string }

export interface Model {
  id: number
  original_filename: string
  current_filename: string
  format: string
  imported_at: string
  size_bytes: number
  purge_pending?: boolean
}

export interface PurgeResult {
  removed: number[]
  failed: { id: number; message: string }[]
}

export interface MeshDetails {
  attribution: { creators: string[]; licenses: string[] }
  triangle_count: number
  dimensions: [number, number, number] | null
  unit: 'mm' | null
}

export interface LibraryChoice {
  id: string
  created_at: string | null
}

export function supportsModelPreview(format: string): boolean {
  return ['stl', '3mf', 'obj'].includes(format.toLowerCase())
}

export class DuplicateModelError extends Error {
  readonly existingFilename: string

  constructor(existingFilename: string) {
    super('This model is already in your Library.')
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
        const response = await fetch(libraryUrl('/api/health'), {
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
  const response = await fetch(libraryUrl(path), options).catch(() => { throw new Error(fallback) })
  const body = await response.json().catch(() => null)
  return decodeJson(response.status, body, fallback)
}

function decodeJson<T>(status: number, body: any, fallback: string): T {
  const detail = body?.detail
  if (status === 409 && ['duplicate_stl', 'duplicate_3mf', 'duplicate_obj'].includes(detail?.code) &&
      typeof detail.existing?.current_filename === 'string') {
    throw new DuplicateModelError(detail.existing.current_filename)
  }
  if (status < 200 || status >= 300 || body === null) {
    throw new Error(typeof detail === 'string' ? detail : fallback)
  }
  return body
}

export function fetchModels(query: string, signal: AbortSignal, deleted = false): Promise<Model[]> {
  const params = new URLSearchParams({ q: query })
  if (deleted) params.set('deleted', 'true')
  return requestJson(`/api/models?${params}`, { signal, cache: 'no-store' }, 'Catalog unavailable.')
}

export async function fetchPreview(id: number, signal: AbortSignal): Promise<ArrayBuffer> {
  const response = await fetch(libraryUrl(`/api/models/${id}/preview`), {
    signal: AbortSignal.any([signal, AbortSignal.timeout(30000)]),
    cache: 'no-store',
  }).catch(() => { throw new Error('Could not load the model preview.') })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'Could not load the model preview.')
  }
  return response.arrayBuffer()
}

export function fetchModelDetails(id: number, signal: AbortSignal): Promise<MeshDetails> {
  return requestJson(`/api/models/${id}/details`, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(60000)]),
    cache: 'no-store',
  }, 'Could not load model geometry details.')
}

export function uploadModel(file: File, signal: AbortSignal, report: (bytes: number) => void): Promise<Model> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    const fallback = 'Import failed. Check your connection to the backend.'
    const abort = () => xhr.abort()
    if (signal.aborted) return reject(signal.reason)
    xhr.open('POST', libraryUrl('/api/models'))
    xhr.responseType = 'json'
    xhr.setRequestHeader('Content-Type', 'application/octet-stream')
    xhr.setRequestHeader('X-Filename', encodeURIComponent(file.name))
    xhr.upload.onprogress = event => report(event.loaded)
    xhr.upload.onload = () => report(file.size)
    xhr.onerror = () => reject(new Error(fallback))
    xhr.onabort = () => reject(signal.reason)
    xhr.onload = () => {
      try { resolve(decodeJson<Model>(xhr.status, xhr.response, fallback)) }
      catch (error) { reject(error) }
    }
    xhr.onloadend = () => signal.removeEventListener('abort', abort)
    signal.addEventListener('abort', abort, { once: true })
    xhr.send(file)
  })
}

export function fetchImportOptions(signal: AbortSignal): Promise<{ max_upload_bytes: number }> {
  return requestJson('/api/import-options', { signal, cache: 'no-store' }, 'Upload limit is unavailable.')
}

export function renameModel(id: number, filename: string): Promise<Model> {
  return requestJson(`/api/models/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ filename }),
  }, 'Rename failed. Enter a valid model filename and check your connection.')
}

export function deleteModel(id: number): Promise<Model> {
  return requestJson(`/api/models/${id}`, {
    method: 'DELETE',
    signal: AbortSignal.timeout(15000),
  }, 'Could not delete the model. Check your connection and try again.')
}

export function restoreModel(id: number): Promise<Model> {
  return requestJson(`/api/models/${id}/restore`, {
    method: 'POST',
    signal: AbortSignal.timeout(15000),
  }, 'Could not restore the model. Check your connection and try again.')
}

export function purgeModels(ids: number[]): Promise<PurgeResult> {
  return requestJson('/api/models/purge', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ids }),
    signal: AbortSignal.timeout(60000),
  }, 'Could not confirm permanent deletion. Check your connection and retry the selection.')
}

export function fetchLibraries(signal: AbortSignal): Promise<{ libraries: LibraryChoice[]; max_backup_bytes: number }> {
  return requestJson('/api/libraries', { signal, cache: 'no-store' }, 'Could not load the available libraries.')
}

export function prepareBackup(theme: string): Promise<{ download_url: string }> {
  return requestJson('/api/backup/prepare', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-PrintHoarder-Theme': theme },
  }, 'Could not prepare the backup. Check your connection and try again.')
}

export function restoreLibrary(file: File): Promise<{ id: string; theme?: 'light' | 'dark' | 'system' }> {
  return requestJson('/api/backup/restore', {
    method: 'POST',
    headers: { 'Content-Type': 'application/zip', 'X-PrintHoarder-Restore': 'replace' },
    body: file,
  }, 'Could not restore the backup. Check your connection and try again.')
}
