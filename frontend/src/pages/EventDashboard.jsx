import { useCallback, useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { api } from '../app/api.js'
import { activeProfile, forgetMembership, isOrganizer as organizes, membershipFor, rememberMembership, useIdentity } from '../app/identity.js'
import { CopyButton, ErrorNote, Notice, PageHead, Panel, STATUS_LABEL, Spinner, money, relative, when } from '../app/ui.jsx'
import Wishlist from '../app/event/Wishlist.jsx'
import DrawSettings from '../app/event/DrawSettings.jsx'
import Organizer from '../app/event/Organizer.jsx'
import Assignment from '../app/event/Assignment.jsx'
import Withdraw from '../app/event/Withdraw.jsx'

const STEPS = [
  { key: 'open', label: 'Gathering' },
  { key: 'drawn', label: 'Drawn' },
  { key: 'revealed', label: 'Revealed' },
]

function Timeline({ status }) {
  const at = STEPS.findIndex((s) => s.key === status)
  return (
    <ol className="timeline" aria-label="Exchange progress">
      {STEPS.map((s, i) => (
        <li key={s.key} className={i < at ? 'is-done' : i === at ? 'is-current' : ''} aria-current={i === at ? 'step' : undefined}>
          <span className="timeline-dot" />
          {s.label}
        </li>
      ))}
    </ol>
  )
}

function Invite({ eventId }) {
  const link = `${window.location.origin}/join/${eventId}`
  return (
    <Panel kicker="Bring your people" title="Invite link" className="panel-invite">
      <div className="invite">
        <code className="invite-link">{link}</code>
        <CopyButton text={link} label="Copy link" />
      </div>
      <p className="small muted">
        Or share the code <code>{eventId}</code>
      </p>
    </Panel>
  )
}

function Roster({ roster, meId }) {
  const active = roster.filter((p) => p.status === 'active')
  const gone = roster.filter((p) => p.status !== 'active')
  return (
    <Panel kicker={`${active.length} taking part`} title="Who’s in">
      <ul className="roster">
        {active.map((p) => (
          <li key={p.participant_id}>
            <span className="avatar avatar-sm" aria-hidden="true">
              {p.display_name.slice(0, 1).toUpperCase()}
            </span>
            {p.display_name}
            {p.participant_id === meId && <span className="tag">you</span>}
          </li>
        ))}
        {gone.map((p) => (
          <li key={p.participant_id} className="is-gone">
            <span className="avatar avatar-sm" aria-hidden="true">
              {p.display_name.slice(0, 1).toUpperCase()}
            </span>
            <s>{p.display_name}</s>
            <span className="tag tag-muted">dropped out</span>
          </li>
        ))}
      </ul>
    </Panel>
  )
}

function RecoverySummary({ result }) {
  if (!result) return null
  if (!result.scenario)
    return <Notice tone="success" title="You’ve dropped out">Nobody else was affected: names hadn’t been drawn yet.</Notice>
  return (
    <Notice tone="success" title="You’ve dropped out, and the draw was repaired">
      {result.scenario === 'already_revealed' ? (
        <>
          {result.preserved_assignment_count} of {result.active_participant_count} assignments stayed exactly the same.{' '}
          {result.notification_recipient_ids.length} {result.notification_recipient_ids.length === 1 ? 'person was' : 'people were'} privately
          given someone new.
        </>
      ) : (
        <>Names hadn’t been revealed yet, so they were quietly redrawn for the {result.active_participant_count} people left.</>
      )}
    </Notice>
  )
}

export default function EventDashboard() {
  const { eventId } = useParams()
  const [params, setParams] = useSearchParams()
  const s = useIdentity()
  const me = activeProfile(s)
  const membership = me ? membershipFor(s, me.userId, eventId) : null
  const isOrganizer = organizes(s, eventId, me?.userId)

  const [event, setEvent] = useState(null)
  const [roster, setRoster] = useState(null)
  const [error, setError] = useState(null)
  const [recovery, setRecovery] = useState(null)

  // Never carry one person's private state (assignment, dropout result) over
  // to the next person when the browser switches profile.
  useEffect(() => {
    setRecovery(null)
  }, [me?.userId])

  const refresh = useCallback(async () => {
    if (!me) return
    try {
      const [e, p] = await Promise.all([api.getEvent(eventId), api.participants(eventId)])
      setEvent(e)
      setRoster(p.items)
      setError(null)
    } catch (err) {
      setError(err)
    }
  }, [eventId, me?.userId])

  // Keep in step with what other people do (joins, draws, dropouts).
  useEffect(() => {
    if (!me) return
    refresh()
    const t = setInterval(() => document.visibilityState === 'visible' && refresh(), 6000)
    window.addEventListener('focus', refresh)
    return () => {
      clearInterval(t)
      window.removeEventListener('focus', refresh)
    }
  }, [refresh])

  // Lost local membership (cleared storage)? The server can still identify an
  // active participant while the event is open.
  useEffect(() => {
    if (!me || membership || !event || event.status !== 'open') return
    api
      .getPreferences(eventId, me.userId)
      .then((p) => rememberMembership(me.userId, { eventId, name: event.name, participantId: p.participant_id, role: isOrganizer ? 'organizer' : 'participant' }))
      .catch(() => {})
  }, [me?.userId, membership, event?.status, eventId])

  if (!me) return <div className="narrow"><PageHead eyebrow="Exchange" title="Sign in to continue" /><Panel><p>Sign in to see event details and participate.</p><Link className="btn btn-primary" to={`/login?next=${encodeURIComponent(`/events/${eventId}`)}`}>Continue to sign in</Link></Panel></div>

  if (error && !event)
    return (
      <div className="narrow">
        <PageHead eyebrow="Exchange" title={error.status === 404 ? 'Exchange not found' : 'Couldn’t load this exchange'} />
        <ErrorNote error={error.status === 404 ? { message: 'It may have been created on a server that has since restarted (data is in memory for now).' } : error} onRetry={refresh} />
        <Link to="/events">Back to your exchanges</Link>
      </div>
    )
  if (!event || !roster)
    return (
      <div className="center-pad">
        <Spinner label="Loading exchange" />
      </div>
    )

  const meP = membership ? roster.find((p) => p.participant_id === membership.participantId) : null
  const activeCount = roster.filter((p) => p.status === 'active').length
  const isActive = meP?.status === 'active'

  return (
    <div className="dash">
      <PageHead eyebrow={isOrganizer ? 'You’re organizing' : 'Secret Santa'} title={event.name}>
        <div className="dash-meta">
          <span className={`status status-${event.status}`}>{STATUS_LABEL[event.status]}</span>
          <dl className="facts">
            <div>
              <dt>Budget</dt>
              <dd>{money(event.budget.amount, event.budget.currency)}</dd>
            </div>
            <div>
              <dt>Joining closes</dt>
              <dd title={when(event.join_deadline)}>{relative(event.join_deadline)}</dd>
            </div>
            <div>
              <dt>Wishlists close</dt>
              <dd title={when(event.wishlist_deadline)}>{relative(event.wishlist_deadline)}</dd>
            </div>
          </dl>
        </div>
        <Timeline status={event.status} />
      </PageHead>

      {params.get('welcome') && (
        <Notice
          tone="gold"
          title="Your exchange is ready ✶"
          action={
            <button className="btn btn-ghost btn-sm" onClick={() => setParams({})}>
              Got it
            </button>
          }
        >
          Share the invite link below. Everyone adds a wishlist and their preferences, then you draw names.
        </Notice>
      )}
      {error && <ErrorNote error={error} onRetry={refresh} />}
      <RecoverySummary result={recovery} />

      {!me ? (
        <Panel>
          <p>Sign in to take part in this exchange.</p>
          <Link className="btn btn-primary" to={`/login?next=/events/${eventId}`}>
            Sign in
          </Link>
        </Panel>
      ) : !membership ? (
        <Panel>
          <p>
            {me.name}, you haven’t joined this exchange{event.status !== 'open' ? ', and names have already been drawn.' : ' yet.'}
          </p>
          {event.status === 'open' && (
            <Link className="btn btn-primary" to={`/join/${eventId}`}>
              Join as {me.name}
            </Link>
          )}
        </Panel>
      ) : null}

      <div className="dash-grid">
        <div className="dash-main">
          {isActive && (
            <>
              <Assignment key={`a-${me.userId}`} event={event} userId={me.userId} />
              <Wishlist key={`w-${me.userId}`} event={event} userId={me.userId} />
              <DrawSettings key={`d-${me.userId}`} event={event} userId={me.userId} me={meP} roster={roster} />
            </>
          )}
          {meP && !isActive && !recovery && (
            <Panel>
              <p className="muted">You dropped out of this exchange.</p>
              <button className="btn btn-ghost btn-sm" onClick={() => forgetMembership(me.userId, eventId)}>
                Remove from my list
              </button>
            </Panel>
          )}
        </div>
        <aside className="dash-side">
          {isOrganizer && <Organizer key={`o-${me.userId}`} event={event} activeCount={activeCount} onChange={refresh} />}
          {event.status === 'open' && <Invite eventId={eventId} />}
          <Roster roster={roster} meId={membership?.participantId} />
          {isActive && (
            <Withdraw
              key={`x-${me.userId}`}
              event={event}
              userId={me.userId}
              onDone={(res) => {
                setRecovery(res)
                refresh()
              }}
            />
          )}
        </aside>
      </div>
    </div>
  )
}
