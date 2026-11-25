import { useEffect, useState } from 'react'
import { useConnection } from './api'
import { Navigation, Panel, Status, pages, type Page } from './components'
import { Import } from './Import'
import { Library } from './Library'

const themes = ['system', 'light', 'dark'] as const
type Theme = (typeof themes)[number]

function currentPage(): Page {
  return pages.find(([id]) => `#${id}` === window.location.hash)?.[0] ?? 'dashboard'
}

function storedTheme(): Theme {
  try {
    const value = localStorage.getItem('printhoarder-theme')
    return themes.find(theme => theme === value) ?? 'system'
  } catch {
    return 'system'
  }
}

export function App() {
  const [page, setPage] = useState(currentPage)
  const [theme, setTheme] = useState(storedTheme)
  const connection = useConnection()
  const title = pages.find(([id]) => id === page)?.[1]

  useEffect(() => {
    const onHashChange = () => setPage(currentPage())
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    try {
      localStorage.setItem('printhoarder-theme', theme)
    } catch {
      // The selected theme still applies for this session.
    }
  }, [theme])

  useEffect(() => {
    document.title = `${title} | PrintHoarder`
  }, [title])

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <a href="#dashboard">Print<span>Hoarder</span></a>
          <p>Hoard smarter. Print more.</p>
        </div>
        <Navigation page={page} />
      </aside>
      <main>
        <header className="page-header">
          <h1>{title}</h1>
          <Status connection={connection} />
        </header>
        {page === 'dashboard' && (
          <Panel title="Model library">
            <p>Browse the model records in your local catalog.</p>
            <a className="action" href="#library">Open library <span aria-hidden="true">→</span></a>
          </Panel>
        )}
        {page === 'library' && (connection.state === 'connected'
          ? <Library />
          : <Panel title={connection.state === 'checking' ? 'Checking connection' : 'Catalog unavailable'}>
              <p>The library is available when the local catalog is ready.</p>
            </Panel>
        )}
        {page === 'import' && <Import ready={connection.state === 'connected'} />}
        {page === 'review' && <Panel title="No items to review"><p>Import and rename models directly from the Import and Library pages.</p></Panel>}
        {page === 'settings' && (
          <Panel title="Appearance">
            <label htmlFor="theme">Theme</label>
            <select id="theme" value={theme} onChange={event => setTheme(event.target.value as Theme)}>
              <option value="system">System</option>
              <option value="light">Light</option>
              <option value="dark">Dark</option>
            </select>
          </Panel>
        )}
      </main>
    </div>
  )
}
