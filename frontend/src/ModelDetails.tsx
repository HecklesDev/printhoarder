import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { fetchModelDetails, type MeshDetails, type Model } from './api'

export function ModelDetails({ model, onClose }: { model: Model; onClose: () => void }) {
  const titleId = useId()
  const dialogRef = useRef<HTMLDialogElement>(null)
  const [details, setDetails] = useState<MeshDetails>()
  const [error, setError] = useState('')

  useLayoutEffect(() => {
    const dialog = dialogRef.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    void fetchModelDetails(model.id, controller.signal).then(result => {
      if (!controller.signal.aborted) setDetails(result)
    }).catch((failure: unknown) => {
      if (!controller.signal.aborted) {
        setError(failure instanceof Error ? failure.message : 'Could not load model geometry details.')
      }
    })
    return () => controller.abort()
  }, [model.id])

  return (
    <dialog ref={dialogRef} className="model-details" aria-labelledby={titleId} onCancel={event => {
      event.preventDefault()
      onClose()
    }}>
      <header className="preview-heading">
        <h2 id={titleId}>{model.current_filename}</h2>
        <button type="button" className="secondary" autoFocus onClick={onClose}>Close details</button>
      </header>
      <dl className="model-properties">
        {model.original_filename !== model.current_filename && (
          <><dt>Original filename</dt><dd>{model.original_filename}</dd></>
        )}
        <dt>Format</dt><dd>{model.format.toUpperCase()}</dd>
        <dt>Imported</dt><dd><time dateTime={model.imported_at}>{new Date(model.imported_at).toLocaleString()}</time></dd>
        <dt>File size</dt><dd>{model.size_bytes >= 1024 && (
          <>{(model.size_bytes / (model.size_bytes >= 1048576 ? 1048576 : 1024)).toLocaleString(undefined, { maximumFractionDigits: 2 })} {model.size_bytes >= 1048576 ? 'MiB' : 'KiB'} · </>
        )}{model.size_bytes.toLocaleString()} bytes</dd>
        {details && (
          <>
            <dt>Embedded creator</dt><dd>{details.attribution.creators.join(' · ') || 'Unknown'}</dd>
            <dt>Embedded license</dt><dd>{details.attribution.licenses.join(' · ') || 'Unknown'}</dd>
            <dt>Triangles</dt><dd>{details.triangle_count.toLocaleString()}</dd>
            <dt>Dimensions (X × Y × Z)</dt>
            <dd>{details.dimensions
              ? `${details.dimensions.map(value => value.toLocaleString(undefined, { maximumSignificantDigits: 6 })).join(' × ')} ${details.unit ?? '(units unspecified)'}`
              : 'Unavailable'}
            </dd>
          </>
        )}
      </dl>
      {!details && !error && <p role="status">Measuring model geometry…</p>}
      {error && <p className="form-error" role="alert">{error}</p>}
    </dialog>
  )
}
