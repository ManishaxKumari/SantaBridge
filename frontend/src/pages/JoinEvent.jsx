import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../app/api.js'
import { activeProfile, ensureProfile, membershipFor, rememberMembership, useIdentity } from '../app/identity.js'
import { ErrorNote, Field, Notice, PageHead, Panel, Spinner, money, relative, when } from '../app/ui.jsx'

/** Accept a bare event id or any link that contains one. */
function parseCode(input) {
  const m = input.trim().match(/evt_[a-f0-9]+/i)
  return m ? m[0] : null
}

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
            const id = parseCode(code)
            if (!id) return setError('That doesn’t look like an invite. Codes start with “evt_”.')
            navigate(`/join/${id}`)
          }}
        >
          <Field label="Invite link or code" id="code" error={error}>
            <input
              id="code"
              autoFocus
              value={code}
              onChange={(e) => (setCode(e.target.value), setError(null))}
              placeholder="https://…/join/evt_… or evt_…"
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

export default function JoinEvent() {
  const { eventId } = useParams()
  const s = useIdentity()
  const me = activeProfile(s)
  const navigate = useNavigate()
  const [event, setEvent] = useState(null)
  const [loadError, setLoadError] = useState(null)
  const [name, setName] = useState(me?.name ?? '')
  const [nameError, setNameError] = useState(null)
  const [busy, setBusy] = useState(false)
  const [apiError, setApiError] = useState(null)
  const [someoneElse, setSomeoneElse] = useState(false)

  useEffect(() => {
    if (!eventId) return
    let live = true
    setEvent(null)
    setLoadError(null)
    api
      .getEvent(eventId)
      .then((e) => live && setEvent(e))
      .catch((e) => live && setLoadError(e))
    return () => {
      live = false
    }
  }, [eventId])

  useEffect(() => {
    setName(me?.name ?? '')
    setSomeoneElse(false)
  }, [me?.userId])

  if (!eventId) return <EnterCode />

  const membership = me && !someoneElse ? membershipFor(s, me.userId, eventId) : null

  const join = async (e) => {
    e.preventDefault()
    setApiError(null)
    if (!name.trim()) return setNameError('Tell your friends who you are.')
    setBusy(true)
    try {
      // Joining as a different name means a different person in this browser.
      const profile = me && me.name.toLowerCase() === name.trim().toLowerCase() ? me : ensureProfile(name)
      const existing = membershipFor(s, profile.userId, eventId)
      if (!existing) {
        const participant = await api.join(eventId, profile.userId, name.trim())
        rememberMembership(profile.userId, {
          eventId,
          name: event.name,
          participantId: participant.participant_id,
          role: 'participant',
        })
      }
      navigate(`/events/${eventId}`)
    } catch (err) {
      if (err.status === 409 && /already joined/i.test(err.message)) {
        navigate(`/events/${eventId}`)
        return
      }
      setApiError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="narrow">
      {!event && !loadError && (
        <div className="center-pad">
          <Spinner label="Finding exchange" />
        </div>
      )}
      {loadError && (
        <>
          <PageHead eyebrow="Join" title="Invite not found" />
          <ErrorNote error={loadError.status === 404 ? { message: 'This exchange doesn’t exist, or the link is incomplete.' } : loadError} />
          <p>
            <Link to="/join">Try another code</Link>
          </p>
        </>
      )}
      {event && (
        <>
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

          {membership ? (
            <Notice
              tone="success"
              title={`${me.name}, you’re already in.`}
              action={
                <div className="btn-row">
                  <button
                    className="btn btn-ghost btn-sm"
                    onClick={() => {
                      setSomeoneElse(true)
                      setName('')
                    }}
                  >
                    Not {me.name}?
                  </button>
                  <Link className="btn btn-primary btn-sm" to={`/events/${eventId}`}>
                    Open event
                  </Link>
                </div>
              }
            />
          ) : event.status !== 'open' ? (
            <Notice tone="error" title="Names have already been drawn">
              This exchange isn’t taking new people any more. Ask the organizer.
            </Notice>
          ) : new Date(event.join_deadline) < new Date() ? (
            <Notice tone="error" title="Joining has closed">
              The join deadline was {when(event.join_deadline)}.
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
        </>
      )}
    </div>
  )
}
