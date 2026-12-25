import type { ReactNode } from 'react'
import { ApiError } from '../api'

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null
  const lines = error instanceof ApiError ? error.lines : []
  return (
    <div className="notice error" role="alert">
      <strong>{error instanceof Error ? error.message : '發生未預期的錯誤。'}</strong>
      {lines.length > 0 && (
        <ul>
          {lines.map((line, index) => (
            <li key={index}>{line}</li>
          ))}
        </ul>
      )}
    </div>
  )
}

export function Warnings({ items }: { items: string[] }) {
  if (items.length === 0) return null
  return (
    <div className="notice warning">
      <strong>注意事項</strong>
      <ul>
        {items.map((item, index) => (
          <li key={index}>{item}</li>
        ))}
      </ul>
    </div>
  )
}

export function Card(props: { title: string; note?: ReactNode; children: ReactNode }) {
  return (
    <section className="card">
      <h2>{props.title}</h2>
      {props.note && <p className="note">{props.note}</p>}
      {props.children}
    </section>
  )
}

export function Field(props: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="field">
      <span>{props.label}</span>
      {props.children}
      {props.hint && <small>{props.hint}</small>}
    </label>
  )
}

export function Tile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="tile">
      <small>{label}</small>
      <b>{value}</b>
      {hint && <small>{hint}</small>}
    </div>
  )
}

export function Tabs(props: { items: { path: string; label: string }[]; current: string }) {
  return (
    <nav className="tabs">
      {props.items.map((item) => (
        <a
          key={item.path}
          href={`#/${item.path}`}
          aria-current={item.path === props.current ? 'page' : undefined}
        >
          {item.label}
        </a>
      ))}
    </nav>
  )
}

export function Loading({ error }: { error: unknown }) {
  return error ? <ErrorBox error={error} /> : <p className="note">載入中…</p>
}
