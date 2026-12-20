import { useCallback, useEffect, useState } from 'react'
import { useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { TransitionLink as Link } from '../app/TransitionLink.jsx'
import { api } from '../app/api.js'
import { activeProfile, heldCode, rememberInvitation, useIdentity } from '../app/identity.js'
import { invitePath } from '../app/invite.js'
import { ErrorNote, Notice, PageHead, Panel, ROLE_LABEL, STATUS_LABEL, Spinner, money, relative, when } from '../app/ui.jsx'
import Wishlist from '../app/event/Wishlist.jsx'
import DrawSettings from '../app/event/DrawSettings.jsx'
import Organizer from '../app/event/Organizer.jsx'
import Invitations from '../app/event/Invitations.jsx'
import Assignment from '../app/event/Assignment.jsx'
import Withdraw from '../app/event/Withdraw.jsx'
import PrivacySettings from '../app/event/PrivacySettings.jsx'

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

/** Organizers aren't participants until they join, with an invitation like everyone else. */
function OrganizerJoin({ event, joinError }) {
  const navigate = useNavigate()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(joinError ? { message: joinError } : null)
  const canJoin = event.status === 'open' && new Date(event.join_deadline) > new Date()

  const join = async () => {
    setBusy(true)
    setError(null)
    try {
      let code = (await api.listInvitations(event.event_id))
        .filter((invitation) => invitation.status === 'active')
        .map((invitation) => heldCode(invitation.invitation_id))
        .find(Boolean)
      if (!code) {
        const invitation = await api.createInvitation(event.event_id)
        rememberInvitation(invitation)
        code = invitation.code
      }
      navigate(invitePath(code), { viewTransition: true })
    } catch (err) {
      setError(err)
      setBusy(false)
    }
  }

  return (
    <Panel>
      <div className="stack">
        <p>You’re organizing this exchange but not taking part{canJoin ? ' yet' : ''}.</p>
        <ErrorNote error={error} />
        {canJoin && (
          <div className="btn-row">
            <button className="btn btn-primary" onClick={join} disabled={busy}>
              {busy ? 'One moment…' : 'Join the exchange'}
            </button>
          </div>
        )}
      </div>
    </Panel>
  )
}

function Roster({ roster, meId, eventId }) {
  const [open, setOpen] = useState({})
  const [contacts, setContacts] = useState({})
  const [loading, setLoading] = useState(null)
  const [contactErrors, setContactErrors] = useState({})
  const revealContact = async (person) => {
    if (open[person.participant_id]) return setOpen((old) => ({ ...old, [person.participant_id]: false }))
    setLoading(person.participant_id)
    setContactErrors((old) => ({ ...old, [person.participant_id]: '' }))
    try {
      const item = await api.getParticipantContact(eventId, person.participant_id)
      setContacts((old) => ({ ...old, [person.participant_id]: item }))
      setOpen((old) => ({ ...old, [person.participant_id]: true }))
    } catch (err) {
      setContactErrors((old) => ({ ...old, [person.participant_id]: err.message }))
    } finally { setLoading(null) }
  }
  const active = roster.filter((p) => p.status === 'active')
  const gone = roster.filter((p) => p.status !== 'active')
  return (
    <Panel kicker={`${active.length} taking part`} title="Who’s in">
      <ul className="roster">
        {active.map((p) => (
          <li key={p.participant_id} className="roster-person">
            <button className="roster-profile-button" onClick={() => revealContact(p)} aria-expanded={!!open[p.participant_id]} disabled={loading === p.participant_id}>
              <span className="avatar avatar-sm" aria-hidden="true">{p.display_name.slice(0, 1).toUpperCase()}</span>
              <span>{p.display_name}</span>
              {p.participant_id === meId && <span className="tag">you</span>}
              {p.participant_id !== meId && <span className="roster-open-hint">{loading === p.participant_id ? 'Loading…' : 'Profile'}</span>}
            </button>
            {open[p.participant_id] && <div className="roster-contact">{contacts[p.participant_id]?.mobile_number ? <><strong>{contacts[p.participant_id].mobile_number}</strong><span>Unverified phone · shared for this event</span></> : <span>Phone sharing is off for this event.</span>}</div>}
            {contactErrors[p.participant_id] && <small className="field-error">{contactErrors[p.participant_id]}</small>}
          </li>
        ))}
        {gone.map((p) => (
          <li key={p.participant_id} className="is-gone">
            <span className="avatar avatar-sm" aria-hidden="true">
              {p.display_name.slice(0, 1).toUpperCase()}
            </span>
            <s>{p.display_name}</s>
            <span className="tag tag-muted">left the exchange</span>
          </li>
        ))}
      </ul>
    </Panel>
  )
}

function RecoverySummary({ result }) {
  if (!result) return null
  if (!result.scenario)
    return <Notice tone="success" title="You’ve left the exchange">No matches had been made yet, so nobody else was affected.</Notice>
  return (
    <Notice tone="success" title="The exchange has been updated">
      {result.scenario === 'already_revealed' ? (
        <>
          {result.preserved_assignment_count} of {result.active_participant_count} matches stayed the same.{' '}
          {result.notification_recipient_ids.length} {result.notification_recipient_ids.length === 1 ? 'person has' : 'people have'} a new match.
        </>
      ) : (
        <>New matches were made for the {result.active_participant_count} people staying in the exchange.</>
      )}
    </Notice>
  )
}

/** Dropped out, and not the organizer, so the server no longer shows them the event. */
const hasLeft = (m) => m?.role === 'member' && m.participant_status === 'withdrawn'

export default function EventDashboard() {
  const { eventId } = useParams()
  const [params, setParams] = useSearchParams()
  const s = useIdentity()
  const me = activeProfile(s)
  const location = useLocation()

  const [membership, setMembership] = useState(null)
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
      let mine = (await api.myEvents()).find((m) => m.event_id === eventId) ?? null
      // The server closes the event and roster to people who dropped out.
      if (hasLeft(mine)) {
        setMembership(mine)
        setError(null)
        return
      }
      const [e, p] = await Promise.all([api.getEvent(eventId), api.participants(eventId)])
      if (!mine && e.status === 'open') {
        // Memberships created before the My Events index stay unlisted until the
        // backfill runs; while the event is open the server can still identify them.
        mine = await api.getPreferences(eventId, me.userId).then(
          (prefs) => ({ participant_id: prefs.participant_id }),
          () => null,
        )
      }
      setMembership(mine)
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

  if (!me) return <div className="narrow"><PageHead eyebrow="Exchange" title="Sign in to continue" /><Panel><p>Sign in to see event details and participate.</p><Link className="btn btn-primary" to={`/login?next=${encodeURIComponent(`/events/${eventId}`)}`}>Continue to sign in</Link></Panel></div>

  if (hasLeft(membership))
    return (
      <div className="narrow">
        <PageHead eyebrow="Your exchange" title={membership.name} />
        {recovery ? (
          <RecoverySummary result={recovery} />
        ) : (
          <Panel>
            <p className="muted">You’ve left this exchange.</p>
          </Panel>
        )}
        <p>
          <Link to="/events">Back to your exchanges</Link>
        </p>
      </div>
    )

  if (error && !event)
    return (
      <div className="narrow">
        <PageHead eyebrow="Exchange" title={error.status === 404 ? 'Exchange not found' : 'Couldn’t load this exchange'} />
        <ErrorNote error={error.status === 404 ? { message: 'It doesn’t exist, or you’re not part of it. If you were invited, open the invite link your organizer shared.' } : error} onRetry={refresh} />
        <Link to="/events">Back to your exchanges</Link>
      </div>
    )
  if (!event || !roster)
    return (
      <div className="center-pad">
        <Spinner label="Loading exchange" />
      </div>
    )

  const isOrganizer = event.organizer_id === me.userId
  const meP = roster.find((p) => p.participant_id === membership?.participant_id) ?? null
  const activeCount = roster.filter((p) => p.status === 'active').length
  const isActive = meP?.status === 'active'

  return (
    <div className="dash">
      <PageHead eyebrow={ROLE_LABEL[membership?.role ?? (isOrganizer ? 'organizer' : 'member')]} title={event.name}>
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
          title="Your exchange is ready"
          action={
            <button className="btn btn-ghost btn-sm" onClick={() => setParams({})}>
              Got it
            </button>
          }
        >
          Share the invitation below. Your friends can add gift ideas and preferences before you draw names.
        </Notice>
      )}
      {error && <ErrorNote error={error} onRetry={refresh} />}
      <RecoverySummary result={recovery} />

      {isOrganizer && !membership?.participant_id && (
        <OrganizerJoin event={event} joinError={location.state?.joinError} />
      )}

      <div className="dash-grid">
        <div className="dash-main">
          {isActive && (
            <>
              <Assignment key={`a-${me.userId}`} event={event} userId={me.userId} />
              <Wishlist key={`w-${me.userId}`} event={event} userId={me.userId} />
              <DrawSettings key={`d-${me.userId}`} event={event} userId={me.userId} me={meP} roster={roster} />
              <PrivacySettings key={`p-${me.userId}`} eventId={eventId} />
            </>
          )}
          {meP && !isActive && !recovery && (
            <Panel>
              <p className="muted">You’ve left the exchange, but you’re still its organizer.</p>
            </Panel>
          )}
        </div>
        <aside className="dash-side">
          {isOrganizer && <Organizer key={`o-${me.userId}`} event={event} activeCount={activeCount} onChange={refresh} />}
          {isOrganizer && <Invitations key={`i-${me.userId}`} event={event} />}
          <Roster roster={roster} meId={membership?.participant_id} eventId={eventId} />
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
