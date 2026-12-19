import { useState } from 'react'
import { motion } from 'framer-motion'

export function PageHead({ eyebrow, title, children }) {
  return (
    <header className="page-head">
      {eyebrow && <p className="kicker">{eyebrow}</p>}
      <motion.h1
        className="page-title"
        initial={{ opacity: 0, y: 24 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.9, ease: [0.19, 1, 0.22, 1] }}
      >
        {title}
      </motion.h1>
      {children && <div className="page-lede">{children}</div>}
    </header>
  )
}

export function Field({ label, hint, error, children, id }) {
  return (
    <div className={`field ${error ? 'has-error' : ''}`}>
      <label htmlFor={id}>{label}</label>
      {children}
      {hint && !error && <p className="field-hint">{hint}</p>}
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
    </div>
  )
}

export function Notice({ tone = 'info', title, children, action }) {
  return (
    <div className={`notice notice-${tone}`} role={tone === 'error' ? 'alert' : 'status'}>
      <div>
        {title && <p className="notice-title">{title}</p>}
        {children && <div className="notice-body">{children}</div>}
      </div>
      {action}
    </div>
  )
}

export function ErrorNote({ error, onRetry }) {
  if (!error) return null
  return (
    <Notice
      tone="error"
      title={error.code === 'network' ? 'Server unreachable' : 'Something didn’t work'}
      action={
        onRetry && (
          <button className="btn btn-ghost btn-sm" onClick={onRetry}>
            Try again
          </button>
        )
      }
    >
      {error.message}
    </Notice>
  )
}

export function Spinner({ label = 'Loading' }) {
  return (
    <span className="spinner" role="status">
      <span className="spinner-dot" aria-hidden="true" />
      <span className="sr-only">{label}</span>
    </span>
  )
}

export function Panel({ title, kicker, action, children, className = '' }) {
  return (
    <section className={`panel ${className}`}>
      {(title || action) && (
        <header className="panel-head">
          <div>
            {kicker && <p className="kicker kicker-sm">{kicker}</p>}
            {title && <h2 className="panel-title">{title}</h2>}
          </div>
          {action}
        </header>
      )}
      {children}
    </section>
  )
}

export function CopyButton({ text, label = 'Copy' }) {
  const [done, setDone] = useState(false)
  return (
    <button
      type="button"
      className="btn btn-ghost btn-sm"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text)
        } catch {
          window.prompt('Copy this:', text)
        }
        setDone(true)
        setTimeout(() => setDone(false), 1800)
      }}
    >
      {done ? 'Copied ✓' : label}
    </button>
  )
}

export function money(amount, currency) {
  const n = Number(amount)
  try {
    return new Intl.NumberFormat(undefined, { style: 'currency', currency, maximumFractionDigits: n % 1 ? 2 : 0 }).format(n)
  } catch {
    return `${currency} ${n}`
  }
}

export function when(iso) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(iso))
}

export function relative(iso) {
  const diff = new Date(iso) - Date.now()
  const abs = Math.abs(diff)
  const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' })
  if (abs < 3600e3) return rtf.format(Math.round(diff / 60e3), 'minute')
  if (abs < 86400e3) return rtf.format(Math.round(diff / 3600e3), 'hour')
  return rtf.format(Math.round(diff / 86400e3), 'day')
}

export const ROLE_LABEL = {
  organizer: 'Organizer',
  member: 'Participant',
  organizer_and_member: 'Organizer & participant',
}

export const STATUS_LABEL = {
  open: 'Open for joining',
  drawn: 'Names drawn',
  revealed: 'Revealed',
  closed: 'Closed',
}
