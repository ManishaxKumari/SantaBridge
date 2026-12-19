import { useState } from 'react'
import { api } from '../api.js'
import { ErrorNote, Notice, Panel } from '../ui.jsx'

const DRAW_ERRORS = {
  matching_failed: {
    title: 'No fair draw exists with these rules',
    body: 'Someone has ruled out too many people, or the restrictions form a dead end. Ask a few people to relax their “please don’t” choices, then try again.',
  },
  insufficient_participants: { title: 'Not enough people yet', body: 'You need at least two people, and three or more makes it a surprise.' },
  draw_conflict: { title: 'The event changed', body: 'Someone joined or the draw moved on in the meantime. Refreshed: try again.' },
}

export default function Organizer({ event, activeCount, onChange }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [confirming, setConfirming] = useState(false)

  const run = async (fn) => {
    setBusy(true)
    setError(null)
    try {
      await fn()
      setConfirming(false)
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
      onChange()
    }
  }

  const known = error && DRAW_ERRORS[error.code]

  return (
    <Panel kicker="Organizer" title="Run the draw" className="panel-organizer">
      {event.status === 'open' && (
        <>
          <p className="muted">
            {activeCount} {activeCount === 1 ? 'person has' : 'people have'} joined. Drawing locks the exchange: no new
            joiners, wishlists or preferences.
          </p>
          {!confirming ? (
            <button className="btn btn-primary" onClick={() => setConfirming(true)} disabled={activeCount < 2}>
              Draw names
            </button>
          ) : (
            <div className="confirm">
              <p>Draw names for {activeCount} people now?</p>
              <div className="btn-row">
                <button className="btn btn-primary" disabled={busy} onClick={() => run(() => api.draw(event.event_id, event.draw_version))}>
                  {busy ? 'Drawing…' : 'Yes, draw'}
                </button>
                <button className="btn btn-ghost" onClick={() => setConfirming(false)}>
                  Not yet
                </button>
              </div>
            </div>
          )}
          {activeCount < 2 && <p className="small muted">Share the invite link to get at least two people in.</p>}
        </>
      )}

      {event.status === 'drawn' && (
        <>
          <p className="muted">
            Names are drawn and sealed. Not even you can see the pairs. Reveal when you want everyone to find out who
            they’re gifting.
          </p>
          <button className="btn btn-gold" disabled={busy} onClick={() => run(() => api.reveal(event.event_id, event.draw_version))}>
            {busy ? 'Revealing…' : 'Reveal to everyone'}
          </button>
        </>
      )}

      {event.status === 'revealed' && (
        <p className="muted">
          Revealed. Everyone can now open their own assignment. If someone drops out, only the people affected get a
          new one.
        </p>
      )}

      {known ? (
        <Notice tone="error" title={known.title}>
          {known.body}
          <span className="small muted block">Server: {error.message}</span>
        </Notice>
      ) : (
        <ErrorNote error={error} />
      )}
      <p className="small muted">Draw version {event.draw_version || '—'}</p>
    </Panel>
  )
}
