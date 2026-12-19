import { useSyncExternalStore } from 'react'

/**
 * Development identity, kept in localStorage.
 *
 * The backend currently trusts a client-supplied user_id and uses one fixed
 * organizer identity, so this module stands in for Cognito: a "profile" is a
 * display name + generated user_id. Several profiles can live in one browser so
 * a single person can demo a whole exchange. Replace with Cognito sessions
 * before production. Nothing here is a security boundary.
 */

const KEY = 'secret-santa-sorted.v1'
const empty = { profiles: [], activeUserId: null, memberships: {}, organized: [], seen: {} }

let state = load()
const listeners = new Set()

function load() {
  try {
    return { ...empty, ...JSON.parse(localStorage.getItem(KEY) ?? '{}') }
  } catch {
    return { ...empty }
  }
}

function commit(next) {
  state = next
  localStorage.setItem(KEY, JSON.stringify(state))
  listeners.forEach((l) => l())
}

window.addEventListener('storage', (e) => {
  if (e.key === KEY) {
    state = load()
    listeners.forEach((l) => l())
  }
})

const subscribe = (l) => (listeners.add(l), () => listeners.delete(l))
export const useIdentity = () => useSyncExternalStore(subscribe, () => state)

export const activeProfile = (s = state) => s.profiles.find((p) => p.userId === s.activeUserId) ?? null

export function createProfile(name) {
  const clean = name.trim().slice(0, 120)
  const userId = `usr_${crypto.randomUUID().replace(/-/g, '').slice(0, 16)}`
  const profile = { userId, name: clean }
  commit({ ...state, profiles: [...state.profiles, profile], activeUserId: userId })
  return profile
}

/** Reuse a same-named profile instead of creating duplicates. */
export function ensureProfile(name) {
  const existing = state.profiles.find((p) => p.name.toLowerCase() === name.trim().toLowerCase())
  if (existing) {
    switchProfile(existing.userId)
    return existing
  }
  return createProfile(name)
}

export function switchProfile(userId) {
  commit({ ...state, activeUserId: userId })
}

export function removeProfile(userId) {
  const profiles = state.profiles.filter((p) => p.userId !== userId)
  const memberships = { ...state.memberships }
  delete memberships[userId]
  commit({
    ...state,
    profiles,
    memberships,
    activeUserId: state.activeUserId === userId ? (profiles[0]?.userId ?? null) : state.activeUserId,
  })
}

export function rememberMembership(userId, membership) {
  const list = (state.memberships[userId] ?? []).filter((m) => m.eventId !== membership.eventId)
  commit({ ...state, memberships: { ...state.memberships, [userId]: [membership, ...list] } })
}

export function forgetMembership(userId, eventId) {
  const list = (state.memberships[userId] ?? []).filter((m) => m.eventId !== eventId)
  commit({ ...state, memberships: { ...state.memberships, [userId]: list } })
}

export const membershipFor = (s, userId, eventId) => (s.memberships[userId] ?? []).find((m) => m.eventId === eventId) ?? null

/** Events this profile created (the organizer controls are only shown to them). */
export function rememberOrganized(eventId, userId) {
  if (!isOrganizer(state, eventId, userId)) commit({ ...state, organized: [{ eventId, userId }, ...state.organized] })
}
export const isOrganizer = (s, eventId, userId) =>
  !!userId && s.organized.some((o) => typeof o === 'object' && o.eventId === eventId && o.userId === userId)

/** Last assignment this profile saw, used to tell them privately when it changes. */
export function rememberSeen(eventId, userId, value) {
  commit({ ...state, seen: { ...state.seen, [`${eventId}:${userId}`]: value } })
}
export const seenFor = (s, eventId, userId) => (s ?? state).seen[`${eventId}:${userId}`] ?? null
