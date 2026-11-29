import { useId, useLayoutEffect, useRef, useState, type FormEvent } from 'react'

export function DeleteModelDialog<T>({ title, description, confirmLabel, onConfirm, onClose, onDeleted }: {
  title: string
  description: string
  confirmLabel: string
  onConfirm: () => Promise<T>
  onClose: () => void
  onDeleted: (result: T) => void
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
      const result = await onConfirm()
      dialogRef.current?.close()
      onDeleted(result)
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
      <h2 id={titleId}>{title}</h2>
      <p id={descriptionId}>{description}</p>
      <form className="form-controls" onSubmit={submit}>
        <button className="secondary" type="button" autoFocus disabled={pending} onClick={onClose}>Cancel</button>
        <button className="secondary danger" type="submit" disabled={pending}>
          {pending ? 'Deleting…' : confirmLabel}
        </button>
      </form>
      {error && <p className="form-error" role="alert">{error}</p>}
    </dialog>
  )
}
