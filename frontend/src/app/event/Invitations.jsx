import { useCallback, useEffect, useState } from 'react'
import { api } from '../api.js'
import { forgetInvitation, heldCode, rememberInvitation } from '../identity.js'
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
        navigator.share({ title: eventName, text: `Join “${eventName}” on Secret Santa, Sorted`, url: link }).catch(() => {})
      }
    >
      Share
    </button>
  )
}

function InviteItem({ invitation, event, onRefresh, onInfo }) {
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const code = heldCode(invitation.invitation_id)
  const link = code && inviteLink(code)

  const revoke = async () => {
    setBusy(true)
    setError(null)
    try {
      await api.revokeInvitation(event.event_id, invitation.invitation_id)
      forgetInvitation(invitation.invitation_id)
      onInfo('Invite revoked. That link no longer works.')
      await onRefresh()
    } catch (err) {
      if (err.status === 404) {
        forgetInvitation(invitation.invitation_id)
        await onRefresh()
        onInfo('That invite had already expired or been revoked.')
      } else {
        setError(err)
      }
    } finally {
      setBusy(false)
      setConfirming(false)
    }
  }

  return (
    <li>
      {link && invitation.status === 'active' ? (
        <>
          <div className="invite">
            <code className="invite-link">{link}</code>
            <CopyButton text={link} label="Copy link" />
          </div>
          <p className="small muted">Copy it now. The code is only returned once and is not saved in your browser.</p>
        </>
      ) : (
        <p className="small muted">
          {invitation.status === 'active'
            ? 'This link was created earlier. Its code cannot be retrieved again; the existing link still works.'
            : `This invitation is ${invitation.status}.`}
        </p>
      )}
      <p className="small muted" title={when(invitation.created_at)}>
        Created {relative(invitation.created_at)} · Expires {relative(invitation.expires_at)}
      </p>
      <p className="small"><strong>Status:</strong> {invitation.status}</p>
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
          {link && invitation.status === 'active' && <ShareButton link={link} eventName={event.name} />}
          {code && invitation.status === 'active' && <CopyButton text={code} label="Copy code" />}
          {invitation.status === 'active' && (
            <button className="btn btn-danger-ghost btn-sm" onClick={() => setConfirming(true)}>
              Revoke
            </button>
          )}
        </div>
      )}
      <ErrorNote error={error} />
    </li>
  )
}

/** Organizer-only: list persisted metadata; create and revoke only on explicit action. */
export default function Invitations({ event }) {
  const [hours, setHours] = useState(168)
  const [items, setItems] = useState(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [info, setInfo] = useState(null)
  const canCreate = event.status === 'open' && new Date(event.join_deadline) > new Date()

  const refresh = useCallback(async () => {
    setLoading(true)
    try {
      setItems(await api.listInvitations(event.event_id))
      setError(null)
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }, [event.event_id])

  useEffect(() => {
    refresh()
  }, [refresh])

  const create = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    setInfo(null)
    try {
      const invitation = await api.createInvitation(event.event_id, hours)
      rememberInvitation(invitation)
      setItems((current) => [{
        invitation_id: invitation.invitation_id,
        event_id: invitation.event_id,
        created_at: new Date().toISOString(),
        expires_at: invitation.expires_at,
        status: 'active',
      }, ...(current ?? [])])
      setInfo('New invitation created. Copy or share its link now; the secret code will not be shown again after reload.')
      await refresh()
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Panel kicker="Bring your people" title="Invite links" className="panel-invite">
      <div className="stack">
        {info && <Notice>{info}</Notice>}
        {loading && <p className="small muted">Loading invitations…</p>}
        {items?.length > 0 && (
          <ul className="invite-list">
            {items.map((invitation) => (
              <InviteItem key={invitation.invitation_id} invitation={invitation} event={event} onRefresh={refresh} onInfo={setInfo} />
            ))}
          </ul>
        )}
        {!loading && items?.length === 0 && <p className="small muted">No invitations yet. Create one when you’re ready to invite people.</p>}
        {error && <ErrorNote error={error} onRetry={refresh} />}
        {canCreate ? (
          <form className="stack" onSubmit={create}>
            <Field label="New link expires after" id="invite-expiry" hint="Never later than the join deadline.">
              <select id="invite-expiry" value={hours} onChange={(e) => setHours(Number(e.target.value))}>
                {EXPIRY_OPTIONS.map((option) => (
                  <option key={option.hours} value={option.hours}>{option.label}</option>
                ))}
              </select>
            </Field>
            <button className={`btn ${items?.length ? 'btn-ghost' : 'btn-primary'}`} type="submit" disabled={busy || loading || items === null}>
              {busy ? 'Creating…' : items?.length ? 'Create new invite link' : 'Create invite link'}
            </button>
          </form>
        ) : (
          <p className="small muted">This exchange is no longer accepting new invitations.</p>
        )}
      </div>
    </Panel>
  )
}
