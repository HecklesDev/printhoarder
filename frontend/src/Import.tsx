import { useEffect, useState, type FormEvent } from 'react'
import { DuplicateModelError, fetchImportOptions, uploadModel } from './api'
import { Panel } from './components'

export function Import({ ready }: { ready: boolean }) {
  const [file, setFile] = useState<File>()
  const [result, setResult] = useState<{ kind: 'imported' | 'duplicate'; filename: string }>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [maxUploadBytes, setMaxUploadBytes] = useState<number>()
  const limit = maxUploadBytes === undefined ? '' : `${maxUploadBytes / (1024 * 1024)} MiB`
  const tooLarge = maxUploadBytes !== undefined && file !== undefined && file.size > maxUploadBytes

  useEffect(() => {
    if (!ready) return
    const controller = new AbortController()
    void fetchImportOptions(controller.signal).then(options => {
      if (!controller.signal.aborted) setMaxUploadBytes(options.max_upload_bytes)
    }).catch(() => {
      if (!controller.signal.aborted) setMaxUploadBytes(undefined)
    })
    return () => controller.abort()
  }, [ready])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file || busy || !ready || tooLarge) return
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
      <p>Choose one STL, 3MF, or OBJ file{limit ? ` up to ${limit}` : ''}. PrintHoarder stores a copy locally.</p>
      <form onSubmit={submit}>
        <label htmlFor="model-file">Model file</label>
        <div className="form-controls">
          <input
            id="model-file"
            type="file"
            accept=".stl,.3mf,.obj"
            disabled={busy}
            onChange={event => {
              setFile(event.target.files?.[0])
              setError('')
              setResult(undefined)
            }}
          />
          <button className="action" disabled={!ready || !file || busy || tooLarge} type="submit">
            {busy ? 'Importing…' : 'Import model'}
          </button>
        </div>
      </form>
      {!ready && <p>Import is available when the local catalog is ready.</p>}
      {tooLarge && <p className="form-error" role="alert">The selected file exceeds the {limit} upload limit.</p>}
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
