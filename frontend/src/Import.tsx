import { useEffect, useRef, useState, type FormEvent } from 'react'
import { DuplicateModelError, fetchImportOptions, uploadModel } from './api'
import { Panel } from './components'

type Outcome =
  | { kind: 'imported' }
  | { kind: 'duplicate'; filename: string }
  | { kind: 'failed'; message: string }

export function Import({ ready }: { ready: boolean }) {
  const [files, setFiles] = useState<File[]>([])
  const [outcomes, setOutcomes] = useState<(Outcome | undefined)[]>([])
  const [progress, setProgress] = useState<{ current: number; total: number; file: File; bytes: number; last: number }>()
  const [now, setNow] = useState(Date.now)
  const [dragging, setDragging] = useState(false)
  const [maxUploadBytes, setMaxUploadBytes] = useState<number>()
  const running = useRef<AbortController>(null)
  const busy = progress !== undefined
  useEffect(() => {
    if (!busy) return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [busy])
  const waiting = progress ? Math.max(0, Math.floor((now - progress.last) / 1000)) : 0
  const limit = maxUploadBytes === undefined ? '' : `${maxUploadBytes / (1024 * 1024)} MiB`
  const problems = files.map(file => {
    if (!/\.(stl|3mf|obj)$/i.test(file.name)) return 'Choose an STL, 3MF, or OBJ file.'
    if (file.size === 0) return 'This file is empty.'
    if (maxUploadBytes !== undefined && file.size > maxUploadBytes) return `Exceeds the ${limit} per-file limit.`
    return ''
  })
  const pending = files.flatMap((file, index) => {
    const outcome = outcomes[index]
    return !problems[index] && (!outcome || outcome.kind === 'failed') ? [{ file, index }] : []
  })
  const imported = outcomes.filter(outcome => outcome?.kind === 'imported').length
  const duplicates = outcomes.filter(outcome => outcome?.kind === 'duplicate').length
  const failed = files.filter((_, index) => problems[index] || outcomes[index]?.kind === 'failed').length

  useEffect(() => () => running.current?.abort(), [])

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

  function choose(next: File[]) {
    setFiles(next)
    setOutcomes([])
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (running.current || !ready || !pending.length) return
    const controller = new AbortController()
    running.current = controller
    try {
      for (const [position, { file, index }] of pending.entries()) {
        const report = (bytes: number) => setProgress({ current: position + 1, total: pending.length, file, bytes, last: Date.now() })
        report(0)
        setOutcomes(previous => previous.map((result, i) => i === index ? undefined : result))
        let outcome: Outcome
        try {
          await uploadModel(file, controller.signal, report)
          outcome = { kind: 'imported' }
        } catch (error) {
          outcome = error instanceof DuplicateModelError
            ? { kind: 'duplicate', filename: error.existingFilename }
            : { kind: 'failed', message: error instanceof Error ? error.message : 'Import failed.' }
        }
        if (controller.signal.aborted) return
        setOutcomes(previous => {
          const next = [...previous]
          next[index] = outcome
          return next
        })
      }
    } finally {
      running.current = null
      if (!controller.signal.aborted) setProgress(undefined)
    }
  }

  return (
    <Panel title="Import models">
      <p>Choose STL, 3MF, or OBJ files{limit ? ` up to ${limit} each` : ''}. PrintHoarder stores copies locally.</p>
      <form onSubmit={submit}>
        <div
          className={dragging ? 'file-drop file-drop-active' : 'file-drop'}
          onDragOver={event => {
            if (!event.dataTransfer.types.includes('Files')) return
            event.preventDefault()
            event.dataTransfer.dropEffect = busy ? 'none' : 'copy'
            setDragging(!busy)
          }}
          onDragLeave={event => {
            if (!(event.relatedTarget instanceof Node) || !event.currentTarget.contains(event.relatedTarget)) {
              setDragging(false)
            }
          }}
          onDrop={event => {
            event.preventDefault()
            setDragging(false)
            if (!busy && event.dataTransfer.files.length) choose(Array.from(event.dataTransfer.files))
          }}
        >
          <label htmlFor="model-file">Drop model files here or browse</label>
          <input
            id="model-file"
            type="file"
            accept=".stl,.3mf,.obj"
            multiple
            disabled={busy}
            onChange={event => {
              const chosen = Array.from(event.currentTarget.files ?? [])
              if (chosen.length) choose(chosen)
              event.currentTarget.value = ''
            }}
          />
        </div>
        <div className="form-controls">
          <button className="action" disabled={!ready || !pending.length || busy} type="submit">
            {busy ? 'Importing…' : outcomes.length && pending.length ? 'Retry failed files' : 'Import files'}
          </button>
          {!!files.length && <button className="secondary" type="button" disabled={busy}
            onClick={() => choose([])}>Clear selection</button>}
        </div>
      </form>
      {!ready && <p>Import is available when the local catalog is ready.</p>}
      {progress && <div>
        <p role="status">File {progress.current} of {progress.total} · {progress.file.name} · {progress.bytes < progress.file.size ? 'Uploading' : 'Upload sent. Waiting for import result.'}</p>
        <progress aria-label="Current file import progress" max={progress.file.size}
          value={progress.bytes < progress.file.size ? progress.bytes : undefined} />
        <span> {progress.bytes < progress.file.size
          ? `${Math.floor(100 * progress.bytes / progress.file.size)}% uploaded${waiting >= 5 ? ` · No upload progress for ${waiting}s` : ''}`
          : `Waiting ${waiting}s`}</span>
      </div>}
      {!busy && !!outcomes.length && (
        <p role="status">{imported} imported · {duplicates} {duplicates === 1 ? 'duplicate' : 'duplicates'} · {failed} failed</p>
      )}
      {!!files.length && (
        <ul className="import-results" aria-label="Selected files">
          {files.map((file, index) => {
            const outcome = outcomes[index]
            return (
              <li key={index}>
                <strong>{file.name}</strong>
                {problems[index] && !outcome && <span className="form-error">{problems[index]}</span>}
                {outcome?.kind === 'failed' && <span className="form-error">{outcome.message}</span>}
                {outcome?.kind === 'imported' && <span>Imported</span>}
                {outcome?.kind === 'duplicate' && <span>Already in your Library as {outcome.filename}.</span>}
              </li>
            )
          })}
        </ul>
      )}
      {!busy && !!(imported + duplicates) && <a className="action" href="#library">View library</a>}
    </Panel>
  )
}
