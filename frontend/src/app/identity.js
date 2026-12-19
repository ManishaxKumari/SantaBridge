import React from 'react'
import { useAuth } from 'react-oidc-context'

// Cognito's immutable subject is the only client identity. The local cache below
// stores presentation conveniences only; it is never used for authorization.
// Events and roles are never cached: they come from GET /events/me.
const KEY = 'santabridge.ui.v1'

function load() {
  try {
    // Events and invitations are fetched from the backend, never cached here.
    const { seen = {} } = JSON.parse(localStorage.getItem(KEY) ?? '{}')
    return { seen }
  } catch {
    return { seen: {} }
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

// The backend persists invitation metadata. Raw codes are returned only once
// and are held in memory for the current page session; they are never persisted.
const codes = new Map()

export const heldCode = (invitationId) => codes.get(invitationId) ?? null

export function rememberInvitation(invitation) {
  codes.set(invitation.invitation_id, invitation.code)
}

export function forgetInvitation(invitationId) {
  codes.delete(invitationId)
}

export function rememberSeen(eventId, userId, value) {
  const state = load()
  save({ ...state, seen: { ...state.seen, [`${eventId}:${userId}`]: value } })
}

export const seenFor = (s, eventId, userId) => s?.seen?.[`${eventId}:${userId}`] ?? null
