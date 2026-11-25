import { useState, type FormEvent } from 'react'
import { uploadModel, type Model } from './api'
import { Panel } from './components'

export function Import({ ready }: { ready: boolean }) {
  const [file, setFile] = useState<File>()
  const [imported, setImported] = useState<Model>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file || busy || !ready) return
    const form = event.currentTarget
    setBusy(true)
    setError('')
    setImported(undefined)
    try {
      setImported(await uploadModel(file))
      setFile(undefined)
      form.reset()
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Import failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Panel title="Import an STL">
      <p>Choose one ASCII or binary STL up to 10 MiB. PrintHoarder stores a copy locally.</p>
      <form onSubmit={submit}>
        <label htmlFor="stl-file">STL file</label>
        <div className="form-controls">
          <input
            id="stl-file"
            type="file"
            accept=".stl"
            disabled={busy}
            onChange={event => {
              setFile(event.target.files?.[0])
              setError('')
              setImported(undefined)
            }}
          />
          <button className="action" disabled={!ready || !file || busy} type="submit">
            {busy ? 'Importing…' : 'Import STL'}
          </button>
        </div>
      </form>
      {!ready && <p>Import is available when the local catalog is ready.</p>}
      {error && <p className="form-error" role="alert">{error}</p>}
      {imported && (
        <>
          <p role="status">Imported {imported.current_filename}.</p>
          <a className="action" href="#library">View library</a>
        </>
      )}
    </Panel>
  )
}
