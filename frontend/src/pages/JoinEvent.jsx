import { useCallback, useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { api } from '../app/api.js'
import { activeProfile, useIdentity } from '../app/identity.js'
import { holdPendingInvite, invitePath, isLegacyInvite, parseInvite, takePendingInvite } from '../app/invite.js'
import { ErrorNote, Field, Notice, PageHead, Panel, Spinner, money, relative, when } from '../app/ui.jsx'

const LEGACY_MESSAGE = 'That’s an older event link, which no longer lets people join. Ask the organizer for a new invite link.'

function EnterCode() {
  const navigate = useNavigate()
  const [code, setCode] = useState('')
  const [error, setError] = useState(null)
  return (
    <div className="narrow">
      <PageHead eyebrow="Join an exchange" title="Got an invite?">
        <p>Paste the invite link or code your organizer shared.</p>
      </PageHead>
      <Panel>
        <form
          className="stack"
          noValidate
          onSubmit={(e) => {
            e.preventDefault()
            if (isLegacyInvite(code)) return setError(LEGACY_MESSAGE)
            const parsed = parseInvite(code)
            if (!parsed) return setError('That doesn’t look like a complete invite. Copy the whole link or code and try again.')
            navigate(invitePath(parsed))
          }}
        >
          <Field label="Invite link or code" id="code" error={error}>
            <input
              id="code"
              autoFocus
              autoComplete="off"
              spellCheck={false}
              value={code}
              onChange={(e) => (setCode(e.target.value), setError(null))}
              placeholder="https://…/join#… or the code"
            />
          </Field>
          <button className="btn btn-primary" type="submit">
            Find exchange
          </button>
        </form>
      </Panel>
    </div>
  )
}

function InviteProblem({ title, children }) {
  return (
    <div className="narrow">
      <PageHead eyebrow="Join" title={title} />
      <Notice tone="error">{children}</Notice>
      <p>
        <Link to="/join">Try another code</Link> · <Link to="/events">Your exchanges</Link>
      </p>
    </div>
  )
}

function InvitePreview({ code, me }) {
  const navigate = useNavigate()
  const [event, setEvent] = useState(null)
  const [membership, setMembership] = useState(null)
  const [loadError, setLoadError] = useState(null)
  const [invalid, setInvalid] = useState(false)
  const [closed, setClosed] = useState(false)
  const [name, setName] = useState(me.name)
  const [nameError, setNameError] = useState(null)
  const [busy, setBusy] = useState(false)
  const [apiError, setApiError] = useState(null)

  const load = useCallback(() => {
    let live = true
    // Knowing they're already in is a nicety; the join call enforces it anyway.
    Promise.all([api.resolveInvitation(code), api.myEvents().catch(() => [])]).then(
      ([preview, mine]) => {
        if (!live) return
        setLoadError(null)
        setMembership(mine.find((m) => m.event_id === preview.event_id && m.participant_id) ?? null)
        setEvent(preview)
      },
      (err) => {
        if (!live) return
        if (err.status === 404 || err.status === 422) setInvalid(true)
        else setLoadError(err)
      },
    )
    return () => {
      live = false
    }
  }, [code])

  useEffect(() => load(), [load])

  const join = async (e) => {
    e.preventDefault()
    setApiError(null)
    if (!name.trim()) return setNameError('Tell your friends who you are.')
    setBusy(true)
    try {
      await api.join(event.event_id, code, name.trim())
      navigate(`/events/${event.event_id}`, { replace: true })
    } catch (err) {
      setBusy(false)
      if (err.status === 409 && /already joined/i.test(err.message)) navigate(`/events/${event.event_id}`, { replace: true })
      else if (err.status === 404) setInvalid(true) // expired or revoked since the preview
      else if (err.status === 409 || err.status === 410) setClosed(true)
      else setApiError(err)
    }
  }

  // The API deliberately gives one answer for unknown, expired and revoked codes.
  if (invalid)
    return (
      <InviteProblem title="This invite doesn’t work">
        It may have expired or been revoked, or the exchange has stopped taking new people. Ask the organizer for a new
        invite link.
      </InviteProblem>
    )
  if (loadError)
    return (
      <div className="narrow">
        <PageHead eyebrow="Join" title="Couldn’t open this invite" />
        <ErrorNote error={loadError} onRetry={load} />
      </div>
    )
  if (!event)
    return (
      <div className="narrow">
        <div className="center-pad">
          <Spinner label="Finding exchange" />
        </div>
      </div>
    )

  return (
    <div className="narrow">
      <PageHead eyebrow="You’re invited to" title={event.name}>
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
            <dt>Already in</dt>
            <dd>{event.active_participant_count ?? 0}</dd>
          </div>
        </dl>
      </PageHead>

      {membership?.participant_status === 'withdrawn' ? (
        <Notice tone="error" title="You dropped out of this exchange">
          Dropping out can’t be undone, so you can’t rejoin with this invite.
        </Notice>
      ) : membership ? (
        <Notice
          tone="success"
          title={`${membership.display_name}, you’re already in.`}
          action={
            <Link className="btn btn-primary btn-sm" to={`/events/${event.event_id}`}>
              Open event
            </Link>
          }
        />
      ) : closed ? (
        <Notice tone="error" title="Joining has closed">
          This exchange isn’t taking new people any more. Ask the organizer.
        </Notice>
      ) : (
        <Panel>
          <form className="stack" onSubmit={join} noValidate>
            <Field label="Your name" id="join-name" error={nameError} hint="This is how your Santa will see you.">
              <input
                id="join-name"
                autoFocus
                maxLength={120}
                value={name}
                onChange={(e) => (setName(e.target.value), setNameError(null))}
                placeholder="e.g. Rahul"
              />
            </Field>
            <ErrorNote error={apiError} />
            <button className="btn btn-primary" type="submit" disabled={busy}>
              {busy ? 'Joining…' : 'Join the exchange'}
            </button>
          </form>
        </Panel>
      )}
    </div>
  )
}

export default function JoinEvent() {
  const { eventId: legacyEventId } = useParams()
  const { hash } = useLocation()
  const navigate = useNavigate()
  const me = activeProfile(useIdentity())
  const userId = me?.userId
  const code = hash ? parseInvite(hash) : null

  // Cognito sign-in leaves the site and returns to /join, so carry the code across.
  useEffect(() => {
    if (!userId) {
      if (code) holdPendingInvite(code)
      return
    }
    const pending = takePendingInvite()
    if (!hash && !legacyEventId && pending) navigate(invitePath(pending), { replace: true })
  }, [userId, code, hash, legacyEventId, navigate])

  if (legacyEventId) return <InviteProblem title="This link is out of date">{LEGACY_MESSAGE}</InviteProblem>
  if (!hash) return <EnterCode />
  if (!code)
    return (
      <InviteProblem title="This invite is incomplete">
        Part of the link is missing. Copy the whole link from the organizer’s message and open it again.
      </InviteProblem>
    )
  if (!me)
    return (
      <div className="narrow">
        <PageHead eyebrow="Join an exchange" title="Sign in to continue" />
        <Panel>
          <p>Sign in before opening an event invitation.</p>
          <Link className="btn btn-primary" to="/login?next=/join">
            Continue to sign in
          </Link>
        </Panel>
      </div>
    )
  return <InvitePreview key={`${userId}:${code}`} code={code} me={me} />
}
