import { useState } from 'react'
import { api } from '../api.js'
import { forgetInvitation, heldCode, invitationsFor, rememberInvitation, useIdentity } from '../identity.js'
import { inviteLink } from '../invite.js'
import { CopyButton, ErrorNote, Field, Notice, Panel, relative, when } from '../ui.jsx'

const EXPIRY_OPTIONS = [
  { hours: 24, label: '1 day' },
  { hours: 168, label: '7 days' },
  { hours: 720, label: '30 days' },
]

function ShareButton({ link, eventName }) {
  if (!navigator.share) return null
  return (
    <button
      type="button"
      className="btn btn-ghost btn-sm"
      onClick={() =>
        // Rejects when the person closes the share sheet; nothing to report.
        navigator.share({ title: eventName, text: `Join “${eventName}” on Secret Santa, Sorted`, url: link }).catch(() => {})
      }
    >
      Share
    </button>
  )
}

function InviteItem({ invitation, event, userId, onInactive }) {
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const code = heldCode(invitation.invitationId)
  const link = code && inviteLink(code)

  const revoke = async () => {
    setBusy(true)
    setError(null)
    try {
      await api.revokeInvitation(event.event_id, invitation.invitationId)
      onInactive('Invite revoked. That link no longer works.')
    } catch (err) {
      if (err.status !== 404) {
        setError(err)
        setBusy(false)
        return
      }
      onInactive('That invite had already expired or been revoked.')
    }
    forgetInvitation(event.event_id, userId, invitation.invitationId)
  }

  return (
    <li>
      {link ? (
        <>
          <div className="invite">
            <code className="invite-link">{link}</code>
            <CopyButton text={link} label="Copy link" />
          </div>
          <p className="small muted">Copy it now. For security, the link can’t be shown again after you reload.</p>
        </>
      ) : (
        <p className="small muted">An invite you created earlier. Its link can’t be shown again, but it still works.</p>
      )}
      <p className="small muted" title={when(invitation.expiresAt)}>
        Expires {relative(invitation.expiresAt)}
      </p>
      {confirming ? (
        <div className="confirm">
          <p className="small">Revoke this invite? Nobody new can use it. People who already joined stay in.</p>
          <div className="btn-row">
            <button className="btn btn-danger btn-sm" onClick={revoke} disabled={busy}>
              {busy ? 'Revoking…' : 'Yes, revoke'}
            </button>
            <button className="btn btn-ghost btn-sm" onClick={() => setConfirming(false)} disabled={busy}>
              Keep it
            </button>
          </div>
        </div>
      ) : (
        <div className="btn-row">
          {link && <ShareButton link={link} eventName={event.name} />}
          {code && <CopyButton text={code} label="Copy code" />}
          <button className="btn btn-danger-ghost btn-sm" onClick={() => setConfirming(true)}>
            Revoke
          </button>
        </div>
      )}
      <ErrorNote error={error} />
    </li>
  )
}

/** Organizer-only: create, share and revoke invitation codes while the event is open. */
export default function Invitations({ event, userId }) {
  const s = useIdentity()
  const [hours, setHours] = useState(168)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [info, setInfo] = useState(null)
  const list = invitationsFor(s, event.event_id, userId)

  const create = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    setInfo(null)
    try {
      rememberInvitation(event.event_id, userId, await api.createInvitation(event.event_id, hours))
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  if (new Date(event.join_deadline) <= new Date())
    return (
      <Panel kicker="Bring your people" title="Invite link" className="panel-invite">
        <p className="muted">Joining closed {relative(event.join_deadline)}, so invites no longer work.</p>
      </Panel>
    )

  return (
    <Panel kicker="Bring your people" title="Invite link" className="panel-invite">
      <div className="stack">
        {info && <Notice>{info}</Notice>}
        {list.length > 0 && (
          <ul className="invite-list">
            {list.map((inv) => (
              <InviteItem key={inv.invitationId} invitation={inv} event={event} userId={userId} onInactive={setInfo} />
            ))}
          </ul>
        )}
        <form className="stack" onSubmit={create}>
          <Field label="New link expires after" id="invite-expiry" hint="Never later than the join deadline.">
            <select id="invite-expiry" value={hours} onChange={(e) => setHours(Number(e.target.value))}>
              {EXPIRY_OPTIONS.map((o) => (
                <option key={o.hours} value={o.hours}>
                  {o.label}
                </option>
              ))}
            </select>
          </Field>
          <ErrorNote error={error} />
          <button className={`btn ${list.length ? 'btn-ghost' : 'btn-primary'}`} type="submit" disabled={busy}>
            {busy ? 'Creating…' : list.length ? 'Create another link' : 'Create invite link'}
          </button>
        </form>
      </div>
    </Panel>
  )
}
