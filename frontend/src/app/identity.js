import React from 'react'
import { useAuth } from 'react-oidc-context'

// Cognito's immutable subject is the only client identity. The local cache below
// stores presentation conveniences only; it is never used for authorization.
const KEY = 'santabridge.ui.v1'
const empty = { memberships: {}, organized: [], seen: {} }

function load() {
  try {
    return { ...empty, ...JSON.parse(localStorage.getItem(KEY) ?? '{}') }
  } catch {
    return { ...empty }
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

export function rememberMembership(userId, membership) {
  const state = load()
  const list = (state.memberships[userId] ?? []).filter((m) => m.eventId !== membership.eventId)
  save({ ...state, memberships: { ...state.memberships, [userId]: [membership, ...list] } })
}

export function forgetMembership(userId, eventId) {
  const state = load()
  const list = (state.memberships[userId] ?? []).filter((m) => m.eventId !== eventId)
  save({ ...state, memberships: { ...state.memberships, [userId]: list } })
}

export const membershipFor = (s, userId, eventId) =>
  (s?.memberships?.[userId] ?? []).find((m) => m.eventId === eventId) ?? null

export function rememberOrganized(eventId, userId) {
  const state = load()
  if (!isOrganizer(state, eventId, userId)) save({ ...state, organized: [{ eventId, userId }, ...state.organized] })
}

export const isOrganizer = (s, eventId, userId) =>
  !!userId && (s?.organized ?? []).some((o) => o.eventId === eventId && o.userId === userId)

export function rememberSeen(eventId, userId, value) {
  const state = load()
  save({ ...state, seen: { ...state.seen, [`${eventId}:${userId}`]: value } })
}

export const seenFor = (s, eventId, userId) => s?.seen?.[`${eventId}:${userId}`] ?? null
