import { useState } from 'react'
import { api } from '../api.js'
import { ErrorNote, Notice, Panel } from '../ui.jsx'

const CONSEQUENCE = {
  open: 'You’ll leave the exchange. No matches have been made yet, so nobody else is affected.',
  drawn: 'Your match hasn’t been revealed. We’ll make new matches for the people staying in the exchange.',
  revealed:
    'Matches have already been revealed. We’ll update the matches that need to change and keep the others where possible. What people have already seen can’t be taken back.',
}

export default function Withdraw({ event, userId, onDone }) {
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  const withdraw = async () => {
    setBusy(true)
    setError(null)
    try {
      const res = await api.withdraw(event.event_id, userId, event.status === 'open' ? null : event.draw_version)
      onDone(res)
    } catch (err) {
      setError(
        err.code === 'insufficient_participants'
          ? { message: 'You can’t drop out now: fewer than two people would be left. Ask the organizer instead.' }
          : err,
      )
      setBusy(false)
    }
  }

  return (
    <Panel kicker="Plans changed?" title="Need to leave this exchange?">
      {!confirming ? (
        <button className="btn btn-danger-ghost" onClick={() => setConfirming(true)}>
          Leave the exchange
        </button>
      ) : (
        <div className="confirm">
          <Notice tone="error" title="Leave this exchange?">
            {CONSEQUENCE[event.status] ?? CONSEQUENCE.open} This can’t be undone.
          </Notice>
          <div className="btn-row">
            <button className="btn btn-danger" disabled={busy} onClick={withdraw}>
              {busy ? 'Leaving…' : 'Yes, leave'}
            </button>
            <button className="btn btn-ghost" onClick={() => setConfirming(false)} disabled={busy}>
              Stay in
            </button>
          </div>
        </div>
      )}
      <ErrorNote error={error} />
    </Panel>
  )
}
