import { useEffect, useState, type FormEvent } from 'react'
import { activeLibrary, fetchLibraries, openLibrary, originalLibrary, prepareBackup, restoreLibrary, type LibraryChoice } from './api'
import { Panel } from './components'

function libraryLabel(library: LibraryChoice): string {
  if (!library.created_at) return 'Original library'
  const created = new Date(library.created_at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
  return `Restored ${created} (${library.id.slice(0, 6)})`
}

export function BackupSettings({ ready }: { ready: boolean }) {
  const [libraries, setLibraries] = useState<LibraryChoice[]>([{ id: originalLibrary, created_at: null }])
  const [selected, setSelected] = useState(activeLibrary)
  const [maxBytes, setMaxBytes] = useState(0)
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState<'backup' | 'restore' | null>(null)
  const [listError, setListError] = useState('')
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    fetchLibraries(controller.signal).then(result => {
      setLibraries(result.libraries)
      setMaxBytes(result.max_backup_bytes)
      setListError('')
    }).catch((failure: Error) => {
      if (!controller.signal.aborted) setListError(failure.message)
    })
    return () => controller.abort()
  }, [ready])

  async function downloadBackup() {
    setError('')
    setStatus('')
    setBusy('backup')
    try {
      const { download_url } = await prepareBackup()
      const link = document.createElement('a')
      link.href = download_url
      link.download = ''
      document.body.append(link)
      link.click()
      link.remove()
      setStatus('Backup prepared. Check your browser downloads.')
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not prepare the backup.')
    } finally {
      setBusy(null)
    }
  }

  async function restoreBackup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file || busy) return
    setError('')
    setStatus('')
    if (maxBytes && file.size > maxBytes) {
      setError('This backup exceeds the 2 GiB browser backup limit.')
      return
    }
    setBusy('restore')
    try {
      const { id } = await restoreLibrary(file)
      openLibrary(id)
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not restore the backup.')
      setBusy(null)
    }
  }

  return (
    <Panel title="Backup and restore">
      <p>Download a ZIP of the current library, including its catalog, model files, and Recently deleted items.</p>
      <button className="action backup-download" type="button" disabled={!ready || !!busy} onClick={downloadBackup}>
        {busy === 'backup' ? 'Preparing backup…' : 'Download backup'}
      </button>
      <form onSubmit={restoreBackup}>
        <label htmlFor="backup-file">PrintHoarder backup ZIP</label>
        <div className="form-controls">
          <input id="backup-file" type="file" accept=".zip,application/zip" disabled={!!busy} onChange={event => {
            setFile(event.target.files?.[0] ?? null)
            setError('')
            setStatus('')
          }} />
          <button className="action" type="submit" disabled={!file || !!busy}>
            {busy === 'restore' ? 'Restoring backup…' : 'Restore backup'}
          </button>
        </div>
        <p>Restore opens a separate recovered library. Switch libraries below.</p>
      </form>
      <label htmlFor="backup-library">Library to open</label>
      <div className="form-controls">
        <select id="backup-library" value={selected} disabled={!!busy} onChange={event => setSelected(event.target.value)}>
          {!libraries.some(library => library.id === activeLibrary) && <option value={activeLibrary}>Current library</option>}
          {libraries.map(library => <option key={library.id} value={library.id}>
            {libraryLabel(library)}{library.id === activeLibrary ? ' · Current' : ''}
          </option>)}
        </select>
        <button className="secondary" type="button" disabled={!!busy || selected === activeLibrary} onClick={() => openLibrary(selected)}>
          Open library
        </button>
      </div>
      {listError && <p className="form-error" role="alert">{listError}</p>}
      {error && <p className="form-error" role="alert">{error}</p>}
      <p role="status" hidden={!status && !busy}>
        {busy === 'backup' ? 'Preparing the library snapshot.' : busy === 'restore' ? 'Uploading and checking the backup.' : status}
      </p>
    </Panel>
  )
}
