import { useState, type FormEvent } from 'react'
import { DuplicateModelError, uploadModel } from './api'
import { Panel } from './components'

export function Import({ ready }: { ready: boolean }) {
  const [file, setFile] = useState<File>()
  const [result, setResult] = useState<{ kind: 'imported' | 'duplicate'; filename: string }>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file || busy || !ready) return
    const form = event.currentTarget
    setBusy(true)
    setError('')
    setResult(undefined)
    try {
      const imported = await uploadModel(file)
      setResult({ kind: 'imported', filename: imported.current_filename })
    } catch (failure) {
      if (!(failure instanceof DuplicateModelError)) {
        setError(failure instanceof Error ? failure.message : 'Import failed.')
        return
      }
      setResult({ kind: 'duplicate', filename: failure.existingFilename })
    } finally {
      setBusy(false)
    }
    setFile(undefined)
    form.reset()
  }

  return (
    <Panel title="Import a model">
      <p>Choose one STL or 3MF file up to 10 MiB. PrintHoarder stores a copy locally.</p>
      <form onSubmit={submit}>
        <label htmlFor="model-file">Model file</label>
        <div className="form-controls">
          <input
            id="model-file"
            type="file"
            accept=".stl,.3mf"
            disabled={busy}
            onChange={event => {
              setFile(event.target.files?.[0])
              setError('')
              setResult(undefined)
            }}
          />
          <button className="action" disabled={!ready || !file || busy} type="submit">
            {busy ? 'Importing…' : 'Import model'}
          </button>
        </div>
      </form>
      {!ready && <p>Import is available when the local catalog is ready.</p>}
      {error && <p className="form-error" role="alert">{error}</p>}
      {result && (
        <>
          <p role="status">
            {result.kind === 'duplicate'
              ? <>Already in your Library as <strong>{result.filename}</strong>.</>
              : <>Imported {result.filename}.</>}
          </p>
          <a className="action" href="#library">View library</a>
        </>
      )}
    </Panel>
  )
}
