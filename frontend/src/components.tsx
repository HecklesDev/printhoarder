import type { ReactNode } from 'react'
import type { Connection } from './api'

export const pages = [
  ['dashboard', 'Dashboard'],
  ['library', 'Library'],
  ['import', 'Import'],
  ['review', 'Review Queue'],
  ['settings', 'Settings'],
] as const

export type Page = (typeof pages)[number][0]

const labels = {
  checking: 'Checking backend',
  connected: 'Backend connected',
  degraded: 'Catalog unavailable',
  offline: 'Backend offline',
}

export function Status({ connection }: { connection: Connection }) {
  return (
    <div className="status" role="status">
      <span className={`status-dot ${connection.state}`} aria-hidden="true" />
      {labels[connection.state]}
      {'version' in connection && <span className="version">v{connection.version}</span>}
    </div>
  )
}

export function Navigation({ page }: { page: Page }) {
  return (
    <nav aria-label="Main navigation">
      {pages.map(([id, label]) => (
        <a key={id} href={`#${id}`} aria-current={page === id ? 'page' : undefined}>
          {label}
        </a>
      ))}
    </nav>
  )
}

export function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="panel">
      <h2>{title}</h2>
      {children}
    </section>
  )
}
