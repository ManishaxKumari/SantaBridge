import { useState } from 'react'
import { api } from '../api.js'
import { ErrorNote, Notice, Panel } from '../ui.jsx'

const DRAW_ERRORS = {
  matching_failed: {
    title: 'We couldn’t find a way to make every match fit',
    body: 'Ask a few people to reconsider their restrictions, then try again.',
  },
  insufficient_participants: { title: 'Invite one more person', body: 'At least two people are needed to make an exchange.' },
  draw_conflict: { title: 'This exchange has changed', body: 'Refresh the page and try again.' },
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
      {activeCount} {activeCount === 1 ? 'person has' : 'people have'} joined. Once names are drawn, the guest list and wishlists are set for this exchange.
          </p>
          {!confirming ? (
            <button className="btn btn-primary" onClick={() => setConfirming(true)} disabled={activeCount < 2}>
              Draw names
            </button>
          ) : (
            <div className="confirm">
              <p>Ready to draw names for {activeCount} people?</p>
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
          Your matches are ready. Reveal when you’re ready for everyone to see their own match.
          </p>
          <button className="btn btn-gold" disabled={busy} onClick={() => run(() => api.reveal(event.event_id, event.draw_version))}>
            {busy ? 'Revealing…' : 'Reveal to everyone'}
          </button>
        </>
      )}

      {event.status === 'revealed' && (
        <p className="muted">
          Everyone can now see their own match. If someone needs to leave, we’ll update the exchange while keeping as many existing matches as we can.
        </p>
      )}

      {known ? (
        <Notice tone="error" title={known.title}>
          {known.body}
        </Notice>
      ) : (
        <ErrorNote error={error} />
      )}
    </Panel>
  )
}
