import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../app/api.js'
import { activeProfile, useIdentity } from '../app/identity.js'
import { PageHead, Panel, STATUS_LABEL, money, relative } from '../app/ui.jsx'

function EventRow({ m }) {
  const [event, setEvent] = useState(null)
  const [missing, setMissing] = useState(false)
  useEffect(() => {
    let live = true
    api
      .getEvent(m.eventId)
      .then((e) => live && setEvent(e))
      .catch((e) => live && e.status === 404 && setMissing(true))
    return () => {
      live = false
    }
  }, [m.eventId])

  return (
    <li>
      <Link to={`/events/${m.eventId}`} className="event-row">
        <span className="event-row-main">
          <span className="event-row-name">{m.name}</span>
          <span className="event-row-meta">
            {m.role === 'organizer' ? 'Organizer' : 'Participant'}
            {event && ` · ${money(event.budget.amount, event.budget.currency)} · ${event.active_participant_count ?? 0} people`}
            {event?.status === 'open' && ` · joining closes ${relative(event.join_deadline)}`}
            {missing && ' · no longer on the server'}
          </span>
        </span>
        {event && <span className={`status status-${event.status}`}>{STATUS_LABEL[event.status]}</span>}
        <span aria-hidden="true" className="arrow">
          →
        </span>
      </Link>
    </li>
  )
}

export default function MyEvents() {
  const s = useIdentity()
  const me = activeProfile(s)
  const list = me ? (s.memberships[me.userId] ?? []) : []

  return (
    <div className="narrow">
      <PageHead eyebrow={me ? `Hello, ${me.name}` : 'Welcome'} title="Your exchanges" />
      {!me ? (
        <Panel>
          <p>Sign in to see the exchanges you’re part of.</p>
          <Link className="btn btn-primary" to="/login?next=/events">
            Sign in
          </Link>
        </Panel>
      ) : list.length === 0 ? (
        <Panel className="empty">
          <p className="empty-title">No exchanges yet</p>
          <p>Start one for your friends, or join with an invite link.</p>
          <div className="btn-row">
            <Link className="btn btn-primary" to="/create">
              Create an event
            </Link>
            <Link className="btn btn-ghost" to="/join">
              Join with a code
            </Link>
          </div>
        </Panel>
      ) : (
        <>
          <ul className="event-list">
            {list.map((m) => (
              <EventRow key={m.eventId} m={m} />
            ))}
          </ul>
          <div className="btn-row">
            <Link className="btn btn-primary" to="/create">
              Create another
            </Link>
            <Link className="btn btn-ghost" to="/join">
              Join with a code
            </Link>
          </div>
        </>
      )}
    </div>
  )
}
