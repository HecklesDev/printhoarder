import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { fetchPreview, type Model } from './api'
import type { StlViewer } from './stlViewer'

const controls = [
  ['rotateLeft', 'Rotate left', '←'],
  ['rotateRight', 'Rotate right', '→'],
  ['rotateUp', 'Rotate up', '↑'],
  ['rotateDown', 'Rotate down', '↓'],
  ['zoomIn', 'Zoom in', '+'],
  ['zoomOut', 'Zoom out', '−'],
  ['reset', 'Reset view', 'Reset view'],
] as const

export function ModelPreview({ model, onClose }: { model: Model; onClose: () => void }) {
  const titleId = useId()
  const dialogRef = useRef<HTMLDialogElement>(null)
  const viewportRef = useRef<HTMLDivElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const viewerRef = useRef<StlViewer>(null)
  const [status, setStatus] = useState<'loading' | 'ready' | 'failed'>('loading')
  const [error, setError] = useState('')

  useLayoutEffect(() => {
    const dialog = dialogRef.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])

  useEffect(() => {
    const canvas = canvasRef.current!
    const viewport = viewportRef.current!
    const controller = new AbortController()

    function reportError(message: string) {
      if (controller.signal.aborted) return
      setError(message)
      setStatus('failed')
    }

    function onContextLost() {
      reportError('3D graphics stopped. Close and reopen the preview to try again.')
    }

    async function load() {
      try {
        const [{ createStlViewer }, bytes] = await Promise.all([
          import('./stlViewer'),
          fetchPreview(model.id, controller.signal),
        ])
        if (controller.signal.aborted) return
        viewerRef.current = createStlViewer(canvas, viewport, bytes)
        setStatus('ready')
      } catch (failure) {
        reportError(failure instanceof Error ? failure.message : 'Could not display this model.')
      }
    }

    canvas.addEventListener('webglcontextlost', onContextLost)
    void load()
    return () => {
      controller.abort()
      canvas.removeEventListener('webglcontextlost', onContextLost)
      viewerRef.current?.dispose()
      viewerRef.current = null
    }
  }, [model.id])

  return (
    <dialog
      ref={dialogRef}
      className="model-preview"
      aria-labelledby={titleId}
      onCancel={event => {
        event.preventDefault()
        onClose()
      }}
    >
      <header className="preview-heading">
        <h2 id={titleId}>{model.current_filename}</h2>
        <button type="button" className="secondary" onClick={onClose}>Close preview</button>
      </header>
      <div className="preview-viewport" ref={viewportRef}>
        <canvas
          ref={canvasRef}
          role="img"
          aria-label={`3D preview of ${model.current_filename}`}
          aria-hidden={status !== 'ready'}
        />
        {status === 'loading' && <p className="preview-message" role="status">Loading 3D preview…</p>}
        {status === 'failed' && <p className="preview-message" role="alert">{error}</p>}
      </div>
      {status === 'ready' && (
        <>
          <div className="preview-controls" role="group" aria-label="3D preview controls">
            {controls.map(([action, label, symbol]) => (
              <button
                key={action}
                type="button"
                className="secondary"
                title={label}
                aria-label={label}
                onClick={() => viewerRef.current?.[action]()}
              >{symbol}</button>
            ))}
          </div>
          <p className="preview-tip">Drag to rotate. Scroll or pinch to zoom.</p>
        </>
      )}
    </dialog>
  )
}
