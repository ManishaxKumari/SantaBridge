import { useCallback, useEffect, useState } from 'react'
import { TransitionLink as Link } from '../app/TransitionLink.jsx'
import { api } from '../app/api.js'
import { activeProfile, useIdentity } from '../app/identity.js'
import { ErrorNote, PageHead, Panel, ROLE_LABEL, STATUS_LABEL, Spinner, money, relative } from '../app/ui.jsx'
import BrandLogo from '../brand/BrandLogo.jsx'

function EventRow({ m }) {
  const people = m.active_participant_count
  const closes = new Date(m.join_deadline) > new Date() ? 'closes' : 'closed'
  return (
    <li>
      <Link to={`/events/${m.event_id}`} className="event-row">
        <span className="event-row-main">
          <span className="event-row-name">{m.name}</span>
          <span className="event-row-meta">
            {ROLE_LABEL[m.role]}
            {m.participant_status === 'withdrawn' && ' · you dropped out'}
            {` · ${money(m.budget.amount, m.budget.currency)} · ${people} ${people === 1 ? 'person' : 'people'}`}
            {m.status === 'open' && ` · joining ${closes} ${relative(m.join_deadline)}`}
          </span>
        </span>
        <span className={`status status-${m.status}`}>{STATUS_LABEL[m.status]}</span>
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
  const userId = me?.userId
  const [list, setList] = useState(null)
  const [error, setError] = useState(null)

  const load = useCallback(() => {
    if (!userId) return undefined
    let live = true
    api.myEvents().then(
      (items) => live && (setList(items), setError(null)),
      (err) => live && setError(err),
    )
    return () => {
      live = false
    }
  }, [userId])

  useEffect(() => load(), [load])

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
      ) : error ? (
        <ErrorNote error={error} onRetry={load} />
      ) : !list ? (
        <div className="center-pad">
          <Spinner label="Loading your exchanges" />
        </div>
      ) : list.length === 0 ? (
        <Panel className="empty">
          <BrandLogo variant="icon" tone="gold" />
          <p className="empty-title">No exchanges yet</p>
          <p>Bring your favourite people together, or join an exchange they’ve shared with you.</p>
          <div className="btn-row">
            <Link className="btn btn-primary" to="/create">
              Start an exchange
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
              <EventRow key={m.event_id} m={m} />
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
