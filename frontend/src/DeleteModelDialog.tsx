import { useId, useLayoutEffect, useRef, useState, type FormEvent } from 'react'
import { deleteModel, type Model } from './api'

export function DeleteModelDialog({ model, onClose, onDeleted }: {
  model: Model
  onClose: () => void
  onDeleted: (model: Model) => void
}) {
  const titleId = useId()
  const descriptionId = useId()
  const dialogRef = useRef<HTMLDialogElement>(null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

  useLayoutEffect(() => {
    const dialog = dialogRef.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending) return
    setPending(true)
    setError('')
    try {
      const deleted = await deleteModel(model.id)
      dialogRef.current?.close()
      onDeleted(deleted)
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not delete the model.')
      setPending(false)
    }
  }

  return (
    <dialog
      ref={dialogRef}
      className="delete-dialog"
      aria-labelledby={titleId}
      aria-describedby={descriptionId}
      onCancel={event => {
        event.preventDefault()
        if (!pending) onClose()
      }}
    >
      <h2 id={titleId}>Delete {model.current_filename}?</h2>
      <p id={descriptionId}>You can restore this model from Recently deleted. PrintHoarder keeps the original file.</p>
      <form className="form-controls" onSubmit={submit}>
        <button className="secondary" type="button" autoFocus disabled={pending} onClick={onClose}>Cancel</button>
        <button className="secondary danger" type="submit" disabled={pending}>
          {pending ? 'Deleting…' : 'Delete model'}
        </button>
      </form>
      {error && <p className="form-error" role="alert">{error}</p>}
    </dialog>
  )
}
