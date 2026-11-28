import { useEffect, useState, type FormEvent } from 'react'
import { fetchModels, renameModel, supportsModelPreview, type Model } from './api'
import { Panel } from './components'
import { ModelPreview } from './ModelPreview'

function ModelThumbnail({ id }: { id: number }) {
  const [failed, setFailed] = useState(false)
  return (
    <div className="model-thumbnail">
      {failed ? <span>Thumbnail unavailable</span> : (
        <img
          src={`/api/models/${id}/thumbnail`}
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

  useEffect(() => {
    const controller = new AbortController()
    setModels(undefined)
    setLoadError('')
    void fetchModels(query, controller.signal).then(setModels).catch(error => {
      if (!controller.signal.aborted) setLoadError(error.message)
    })
    return () => controller.abort()
  }, [query, refresh])

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setQuery(searchInput.trim())
    setRefresh(value => value + 1)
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
    <Panel title="Local models">
      <form onSubmit={search}>
        <label htmlFor="filename-search">Search filenames</label>
        <div className="form-controls">
          <input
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
      {loadError && <p className="form-error" role="alert">{loadError}</p>}
      {!loadError && !models && <p role="status">Loading catalog…</p>}
      {models?.length === 0 && (query
        ? <p role="status">No models match “{query}”.</p>
        : <p role="status">Your library is empty. <a href="#import">Import a model</a> to get started.</p>
      )}
      {!!models?.length && (
        <ul className="models">
          {models.map(model => (
            <li key={model.id}>
              <div className="model-summary">
                {supportsModelPreview(model.format) && <ModelThumbnail id={model.id} />}
                <div className="model-info">
                  <strong>{model.current_filename}</strong>
                  {model.current_filename !== model.original_filename && (
                    <span>Originally {model.original_filename}</span>
                  )}
                  <span>{model.format.toUpperCase()} · {model.size_bytes.toLocaleString()} bytes</span>
                </div>
              </div>
              {supportsModelPreview(model.format) && (
                <div className="form-controls">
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
                    aria-label={`Rename ${model.current_filename}`}
                    disabled={renaming}
                    onClick={() => {
                      setEditing(model)
                      setFilename(model.current_filename)
                      setMessage('')
                      setRenameError('')
                    }}
                  >Rename</button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {preview && <ModelPreview model={preview} onClose={() => setPreview(undefined)} />}
    </Panel>
  )
}
