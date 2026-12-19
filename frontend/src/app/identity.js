import React from 'react'
import { useAuth } from 'react-oidc-context'

// Cognito's immutable subject is the only client identity. The local cache below
// stores presentation conveniences only; it is never used for authorization.
// Events and roles are never cached: they come from GET /events/me.
const KEY = 'santabridge.ui.v1'

function load() {
  try {
    // Picking keys drops the event lists that older versions stored here.
    const { seen = {}, invitations = {} } = JSON.parse(localStorage.getItem(KEY) ?? '{}')
    return { seen, invitations }
  } catch {
    return { seen: {}, invitations: {} }
  }
}

function save(next) {
  localStorage.setItem(KEY, JSON.stringify(next))
  window.dispatchEvent(new Event('santabridge-ui-change'))
}

export function useIdentity() {
  const auth = useAuth()
  const [cached, setCached] = React.useState(load)
  React.useEffect(() => {
    const refresh = () => setCached(load())
    window.addEventListener('santabridge-ui-change', refresh)
    window.addEventListener('storage', refresh)
    return () => {
      window.removeEventListener('santabridge-ui-change', refresh)
      window.removeEventListener('storage', refresh)
    }
  }, [])
  const claims = auth.user?.profile
  const userId = auth.isAuthenticated ? claims?.sub : null
  const user = userId
    ? { userId, name: claims?.name || 'SantaBridge member' }
    : null
  return { ...cached, profiles: user ? [user] : [], activeUserId: userId, auth }
}

export const activeProfile = (s) => s?.profiles?.find((p) => p.userId === s.activeUserId) ?? null

// The API has no "list invitations" route and returns a code only once. Keep the
// invitation IDs so the organizer can still revoke after a reload, but hold the
// secret codes in memory only.
const codes = new Map()
const inviteKey = (eventId, userId) => `${eventId}:${userId}`

/** Unexpired invitations this person created in this browser. */
export const invitationsFor = (s, eventId, userId) =>
  (s?.invitations?.[inviteKey(eventId, userId)] ?? []).filter((i) => new Date(i.expiresAt) > new Date())

export const heldCode = (invitationId) => codes.get(invitationId) ?? null

function saveInvitations(state, eventId, userId, list) {
  save({ ...state, invitations: { ...state.invitations, [inviteKey(eventId, userId)]: list } })
}

export function rememberInvitation(eventId, userId, invitation) {
  codes.set(invitation.invitation_id, invitation.code)
  const state = load()
  const entry = { invitationId: invitation.invitation_id, expiresAt: invitation.expires_at }
  saveInvitations(state, eventId, userId, [entry, ...invitationsFor(state, eventId, userId)])
}

export function forgetInvitation(eventId, userId, invitationId) {
  codes.delete(invitationId)
  const state = load()
  saveInvitations(state, eventId, userId, invitationsFor(state, eventId, userId).filter((i) => i.invitationId !== invitationId))
}

export function rememberSeen(eventId, userId, value) {
  const state = load()
  save({ ...state, seen: { ...state.seen, [`${eventId}:${userId}`]: value } })
}

export const seenFor = (s, eventId, userId) => s?.seen?.[`${eventId}:${userId}`] ?? null
