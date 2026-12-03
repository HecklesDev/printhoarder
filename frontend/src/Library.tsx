import { useEffect, useRef, useState, type FormEvent } from 'react'
import {
  deleteModel, fetchModels, libraryUrl, purgeModels, renameModel, restoreModel, supportsModelPreview,
  type Model, type PurgeResult,
} from './api'
import { Panel } from './components'
import { DeleteModelDialog } from './DeleteModelDialog'
import { ModelDetails } from './ModelDetails'
import { ModelPreview } from './ModelPreview'

function ModelThumbnail({ id }: { id: number }) {
  const [failed, setFailed] = useState(false)
  return (
    <div className="model-thumbnail">
      {failed ? <span>Thumbnail unavailable</span> : (
        <img
          src={libraryUrl(`/api/models/${id}/thumbnail`)}
          alt=""
          width={192}
          height={144}
          loading="lazy"
          decoding="async"
          onError={() => setFailed(true)}
        />
      )}
    </div>
  )
}

export function Library() {
  const [models, setModels] = useState<Model[]>()
  const [loadError, setLoadError] = useState('')
  const [searchInput, setSearchInput] = useState('')
  const [query, setQuery] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [editing, setEditing] = useState<Model>()
  const [filename, setFilename] = useState('')
  const [renaming, setRenaming] = useState(false)
  const [renameError, setRenameError] = useState('')
  const [message, setMessage] = useState('')
  const [preview, setPreview] = useState<Model>()
  const [details, setDetails] = useState<Model>()
  const [deleting, setDeleting] = useState<Model>()
  const [showDeleted, setShowDeleted] = useState(false)
  const [restoring, setRestoring] = useState<number>()
  const [restoreError, setRestoreError] = useState('')
  const [selected, setSelected] = useState(() => new Set<number>())
  const [purging, setPurging] = useState<Model[]>()
  const [purgeFailures, setPurgeFailures] = useState<PurgeResult['failed']>([])
  const searchRef = useRef<HTMLInputElement>(null)
  const allCheckbox = useRef<HTMLInputElement>(null)
  const selectedModels = models?.filter(model => selected.has(model.id)) ?? []
  const selectedCount = selectedModels.length
  const allSelected = selectedCount > 0 && selectedCount === models?.length
  const purgeErrors = new Map(purgeFailures.map(failure => [failure.id, failure.message]))

  useEffect(() => {
    if (allCheckbox.current) allCheckbox.current.indeterminate = selectedCount > 0 && !allSelected
  }, [selectedCount, allSelected])

  useEffect(() => {
    const controller = new AbortController()
    setModels(undefined)
    setLoadError('')
    void fetchModels(query, controller.signal, showDeleted)
      .then(records => {
        if (!controller.signal.aborted) setModels(records)
      })
      .catch(error => {
        if (!controller.signal.aborted) setLoadError(error.message)
      })
    return () => controller.abort()
  }, [query, refresh, showDeleted])

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setQuery(searchInput.trim())
    setSelected(new Set())
    setPurgeFailures([])
    setRefresh(value => value + 1)
  }

  function toggleDeleted() {
    setModels(undefined)
    setLoadError('')
    setShowDeleted(value => !value)
    setEditing(undefined)
    setRenameError('')
    setRestoreError('')
    setSelected(new Set())
    setPurgeFailures([])
    setMessage('')
  }

  function modelDeleted(model: Model) {
    setDeleting(undefined)
    if (editing?.id === model.id) setEditing(undefined)
    setMessage(`Moved ${model.current_filename} to Recently deleted.`)
    setRefresh(value => value + 1)
    searchRef.current?.focus()
  }

  function selectModel(id: number, checked: boolean) {
    setSelected(current => {
      const next = new Set(current)
      if (checked) next.add(id)
      else next.delete(id)
      return next
    })
  }

  function modelsPurged(result: PurgeResult) {
    setPurging(undefined)
    setSelected(new Set(result.failed.map(failure => failure.id)))
    setPurgeFailures(result.failed)
    const count = result.removed.length
    setMessage(count ? `Permanently deleted ${count} ${count === 1 ? 'model' : 'models'}.` : '')
    setRefresh(value => value + 1)
    searchRef.current?.focus()
  }

  async function restore(model: Model) {
    if (restoring !== undefined) return
    setRestoring(model.id)
    setRestoreError('')
    setMessage('')
    try {
      const restored = await restoreModel(model.id)
      selectModel(restored.id, false)
      setMessage(`Restored ${restored.current_filename} to the Library.`)
      setRefresh(value => value + 1)
      searchRef.current?.focus()
    } catch (error) {
      setRestoreError(error instanceof Error ? error.message : 'Could not restore the model.')
    } finally {
      setRestoring(undefined)
    }
  }

  async function submitRename(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!editing || renaming) return
    setRenaming(true)
    setRenameError('')
    setMessage('')
    try {
      const updated = await renameModel(editing.id, filename)
      setEditing(undefined)
      setMessage(`Renamed to ${updated.current_filename}.`)
      setRefresh(value => value + 1)
    } catch (error) {
      setRenameError(error instanceof Error ? error.message : 'Rename failed.')
    } finally {
      setRenaming(false)
    }
  }

  return (
    <Panel title={showDeleted ? 'Recently deleted' : 'Local models'}>
      <button className="secondary library-view" type="button" onClick={toggleDeleted}
        disabled={renaming || restoring !== undefined}
      >{showDeleted ? 'Back to Library' : 'Recently deleted'}</button>
      <form onSubmit={search}>
        <label htmlFor="filename-search">Search filenames</label>
        <div className="form-controls">
          <input
            ref={searchRef}
            id="filename-search"
            type="search"
            maxLength={255}
            value={searchInput}
            onChange={event => setSearchInput(event.target.value)}
          />
          <button className="action" type="submit">Search</button>
          {query && (
            <button className="secondary" type="button" onClick={() => {
              setSearchInput('')
              setQuery('')
              setSelected(new Set())
              setPurgeFailures([])
            }}>Clear search</button>
          )}
        </div>
      </form>
      {editing && (
        <form onSubmit={submitRename}>
          <label htmlFor="model-filename">New filename for {editing.current_filename}</label>
          <div className="form-controls">
            <input
              id="model-filename"
              autoFocus
              required
              maxLength={255}
              value={filename}
              disabled={renaming}
              onChange={event => setFilename(event.target.value)}
            />
            <button className="action" disabled={renaming} type="submit">Save name</button>
            <button className="secondary" disabled={renaming} type="button" onClick={() => {
              setEditing(undefined)
              setRenameError('')
            }}>Cancel</button>
          </div>
          {renameError && <p className="form-error" role="alert">{renameError}</p>}
        </form>
      )}
      {message && <p role="status">{message}</p>}
      {!!purgeFailures.length && (
        <p className="form-error" role="alert">Some selections need attention. Review their errors below and retry.</p>
      )}
      {restoreError && <p className="form-error" role="alert">{restoreError}</p>}
      {loadError && <p className="form-error" role="alert">{loadError}</p>}
      {!loadError && !models && <p role="status">Loading catalog…</p>}
      {models?.length === 0 && (
        <p role="status">
          {query ? `No models match “${query}”.` : showDeleted ? 'No deleted models.' : (
            <>Your library is empty. <a href="#import">Import a model</a> to get started.</>
          )}
        </p>
      )}
      {showDeleted && !!models?.length && (
        <div className="form-controls purge-toolbar" role="group" aria-label="Permanent deletion">
          <label className="select-deleted">
            <input
              ref={allCheckbox}
              type="checkbox"
              checked={allSelected}
              onChange={event => setSelected(new Set(event.target.checked ? models.map(model => model.id) : []))}
            />
            Select all shown
          </label>
          <span>{selectedCount} selected</span>
          <button
            className="secondary danger"
            type="button"
            aria-haspopup="dialog"
            disabled={!selectedCount || restoring !== undefined}
            onClick={() => {
              setPurging(selectedModels)
              setMessage('')
              setRestoreError('')
            }}
          >Permanently delete</button>
        </div>
      )}
      {!!models?.length && (
        <ul className="models">
          {models.map(model => (
            <li key={model.id}>
              <div className="model-summary">
                {showDeleted && (
                  <input
                    type="checkbox"
                    aria-label={`Select ${model.current_filename}`}
                    checked={selected.has(model.id)}
                    onChange={event => selectModel(model.id, event.target.checked)}
                  />
                )}
                {!showDeleted && supportsModelPreview(model.format) && <ModelThumbnail id={model.id} />}
                <div className="model-info">
                  <strong>{model.current_filename}</strong>
                  {model.current_filename !== model.original_filename && (
                    <span>Originally {model.original_filename}</span>
                  )}
                  <span>{model.format.toUpperCase()} · {model.size_bytes.toLocaleString()} bytes</span>
                  {showDeleted && model.purge_pending && <span>Permanent deletion pending</span>}
                  {showDeleted && purgeErrors.has(model.id) && (
                    <span className="form-error">{purgeErrors.get(model.id)}</span>
                  )}
                </div>
              </div>
              <div className="form-controls">
                {showDeleted ? (
                  <button
                    className="secondary"
                    type="button"
                    aria-label={`Restore ${model.current_filename}`}
                    disabled={restoring !== undefined || model.purge_pending}
                    onClick={() => void restore(model)}
                  >{restoring === model.id ? 'Restoring…' : 'Restore'}</button>
                ) : (
                  <>
                    {supportsModelPreview(model.format) && (
                      <>
                        <button
                          className="secondary"
                          type="button"
                          aria-haspopup="dialog"
                          aria-label={`3D preview of ${model.current_filename}`}
                          onClick={() => setPreview(model)}
                        >3D preview</button>
                        <button
                          className="secondary"
                          type="button"
                          aria-haspopup="dialog"
                          aria-label={`Details for ${model.current_filename}`}
                          onClick={() => setDetails(model)}
                        >Details</button>
                        <a
                          className="secondary"
                          href={libraryUrl(`/api/models/${model.id}/download`)}
                          aria-label={`Download ${model.current_filename}`}
                          download
                        >Download</a>
                        <button
                          className="secondary"
                          type="button"
                          aria-label={`Rename ${model.current_filename}`}
                          disabled={renaming}
                          onClick={() => {
                            setEditing(model)
                            setFilename(model.current_filename)
                            setMessage('')
                            setRenameError('')
                          }}
                        >Rename</button>
                      </>
                    )}
                    <button
                      className="secondary"
                      type="button"
                      aria-haspopup="dialog"
                      aria-label={`Delete ${model.current_filename}`}
                      disabled={renaming}
                      onClick={() => {
                        setDeleting(model)
                        setMessage('')
                      }}
                    >Delete</button>
                  </>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      {preview && <ModelPreview model={preview} onClose={() => setPreview(undefined)} />}
      {details && <ModelDetails model={details} onClose={() => setDetails(undefined)} />}
      {deleting && (
        <DeleteModelDialog
          title={`Delete ${deleting.current_filename}?`}
          description="You can restore this model from Recently deleted. PrintHoarder keeps the original file."
          confirmLabel="Delete model"
          onConfirm={() => deleteModel(deleting.id)}
          onClose={() => setDeleting(undefined)}
          onDeleted={modelDeleted}
        />
      )}
      {purging && (
        <DeleteModelDialog
          title={`Permanently delete ${purging.length === 1 ? purging[0].current_filename : `${purging.length} models`}?`}
          description="This removes the selected files from PrintHoarder storage and the catalog. This action is irreversible."
          confirmLabel="Permanently delete"
          onConfirm={() => purgeModels(purging.map(model => model.id))}
          onClose={() => setPurging(undefined)}
          onDeleted={modelsPurged}
        />
      )}
    </Panel>
  )
}
