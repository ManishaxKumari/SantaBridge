import { cognitoUserManager } from './cognito.js'

/** Thin client for the SantaBridge FastAPI backend (/api/v1). */

const BASE = (import.meta.env.VITE_API_BASE ?? '') + '/api/v1'

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message)
    this.status = status
    this.code = code
  }
}

/** Retry-After is in seconds, and unreadable cross-origin unless CORS exposes it. */
function rateLimitError(code, retryAfter) {
  const seconds = Number(retryAfter)
  let wait = 'in a little while'
  if (seconds > 0) {
    const n = seconds < 60 ? seconds : Math.ceil(seconds / 60)
    wait = `in ${n} ${seconds < 60 ? 'second' : 'minute'}${n === 1 ? '' : 's'}`
  }
  return new ApiError(429, code ?? 'rate_limited', `Too many attempts. Try again ${wait}.`)
}

/** FastAPI errors arrive as a string, {code, message}, or a validation array. */
function parseError(status, body) {
  const d = body?.detail
  if (typeof d === 'string') return new ApiError(status, null, d)
  if (d && typeof d === 'object' && !Array.isArray(d)) return new ApiError(status, d.code ?? null, d.message ?? 'Request failed.')
  if (Array.isArray(d) && d.length) {
    const first = d[0]
    const field = Array.isArray(first.loc) ? first.loc.filter((x) => x !== 'body').join(' → ') : ''
    const msg = String(first.msg ?? 'Invalid input.').replace(/^Value error, /, '')
    return new ApiError(status, 'validation_error', field ? `${field}: ${msg}` : msg)
  }
  return new ApiError(status, null, status >= 500 ? 'SantaBridge couldn’t complete that request. Please try again in a moment.' : 'Request failed.')
}

async function request(method, path, { body, query, includeIdentityToken = false } = {}) {
  const url = new URL(BASE + path, window.location.origin)
  if (query) Object.entries(query).forEach(([k, v]) => v != null && url.searchParams.set(k, v))
  let res
  try {
    const { cognitoAuth } = await import('./cognito-auth.js')
    const session = await cognitoAuth.fetchAuthSession()
    const user = await cognitoUserManager.getUser()
    const accessToken = session.tokens?.accessToken?.toString() ?? user?.access_token
    const idToken = session.tokens?.idToken?.toString() ?? user?.id_token
    if (!accessToken) throw new ApiError(401, 'unauthenticated', 'Sign in to continue.')
    res = await fetch(url, {
      method,
      headers: {
        Authorization: `Bearer ${accessToken}`,
        ...(body ? { 'Content-Type': 'application/json' } : {}),
        ...(includeIdentityToken && idToken ? { 'X-Cognito-ID-Token': idToken } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    })
  } catch (err) {
    if (err instanceof ApiError) throw err
    throw new ApiError(0, 'network', 'SantaBridge could not connect. Check your connection and try again.')
  }
  const text = await res.text()
  let data = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = null
  }
  if (!res.ok) {
    // The Vite proxy answers 500/502/504 with an empty body when the backend is down.
    if (res.status >= 500 && !data) throw new ApiError(res.status, 'server_error', 'SantaBridge could not complete that request. Please try again in a moment.')
    if (res.status === 429) throw rateLimitError(data?.detail?.code, res.headers.get('Retry-After'))
    throw parseError(res.status, data)
  }
  return data
}

export const api = {
  myIdentity: () => request('GET', '/auth/me'),
  getMyProfile: () => request('GET', '/users/me/profile', { includeIdentityToken: true }),
  saveMyProfile: (payload) => request('PUT', '/users/me/profile', { body: payload, includeIdentityToken: true }),
  listMyAddresses: () => request('GET', '/users/me/addresses', { includeIdentityToken: true }).then((r) => r.items),
  createMyAddress: (payload) => request('POST', '/users/me/addresses', { body: payload, includeIdentityToken: true }),
  updateMyAddress: (addressId, payload) => request('PUT', `/users/me/addresses/${encodeURIComponent(addressId)}`, { body: payload, includeIdentityToken: true }),
  deleteMyAddress: (addressId) => request('DELETE', `/users/me/addresses/${encodeURIComponent(addressId)}`, { includeIdentityToken: true }),
  getMyEventPrivacy: (eventId) => request('GET', `/events/${encodeURIComponent(eventId)}/participants/me/privacy`, { includeIdentityToken: true }),
  saveMyEventPrivacy: (eventId, payload) => request('PUT', `/events/${encodeURIComponent(eventId)}/participants/me/privacy`, { body: payload, includeIdentityToken: true }),
  getParticipantContact: (eventId, participantId) => request('GET', `/events/${encodeURIComponent(eventId)}/participants/${encodeURIComponent(participantId)}/contact`),
  getRecipientDeliveryAddress: (eventId) => request('GET', `/events/${encodeURIComponent(eventId)}/assignments/me/delivery-address`),
  /** Every event the signed-in person organizes or has joined, with their role. */
  myEvents: () => request('GET', '/events/me').then((r) => r.items),
  createEvent: (payload) => request('POST', '/events', { body: payload }),
  getEvent: (eventId) => request('GET', `/events/${encodeURIComponent(eventId)}`),

  /** Organizer only. This response is the only time the server returns the code. */
  createInvitation: (eventId, expiresInHours = 168) =>
    request('POST', `/events/${encodeURIComponent(eventId)}/invitations`, { body: { expires_in_hours: expiresInHours } }),
  /** Organizer-only, metadata only; never contains the invitation code or digest. */
  listInvitations: (eventId) =>
    request('GET', `/events/${encodeURIComponent(eventId)}/invitations`).then((r) => r.items),
  revokeInvitation: (eventId, invitationId) =>
    request('DELETE', `/events/${encodeURIComponent(eventId)}/invitations/${encodeURIComponent(invitationId)}`),
  resolveInvitation: (code) => request('POST', '/invitations/resolve', { body: { code } }),
  join: (eventId, code, displayName) =>
    request('POST', `/events/${encodeURIComponent(eventId)}/join`, { body: { code, display_name: displayName } }),

  participants: (eventId) => request('GET', `/events/${encodeURIComponent(eventId)}/participants`),
  withdraw: (eventId, _userId, expectedDrawVersion) =>
    request('POST', `/events/${encodeURIComponent(eventId)}/participants/me/withdraw`, {
      body: { expected_draw_version: expectedDrawVersion ?? null },
    }),

  getWishlist: (eventId, _userId) => request('GET', `/events/${encodeURIComponent(eventId)}/wishlist/me`),
  saveWishlist: (eventId, _userId, items) =>
    request('POST', `/events/${encodeURIComponent(eventId)}/wishlist`, { body: { items } }),

  getPreferences: (eventId, _userId) =>
    request('GET', `/events/${encodeURIComponent(eventId)}/participants/me/preferences`),
  savePreferences: (eventId, _userId, preferredGiverIds) =>
    request('PUT', `/events/${encodeURIComponent(eventId)}/participants/me/preferences`, {
      body: { preferred_giver_ids: preferredGiverIds },
    }),
  getRestrictions: (eventId, _userId) =>
    request('GET', `/events/${encodeURIComponent(eventId)}/participants/me/restrictions`),
  saveRestrictions: (eventId, _userId, forbiddenGiverIds, forbiddenRecipientIds) =>
    request('PUT', `/events/${encodeURIComponent(eventId)}/participants/me/restrictions`, {
      body: { forbidden_giver_ids: forbiddenGiverIds, forbidden_recipient_ids: forbiddenRecipientIds },
    }),

  draw: (eventId, expectedDrawVersion) =>
    request('POST', `/events/${encodeURIComponent(eventId)}/draws`, { body: { expected_draw_version: expectedDrawVersion } }),
  reveal: (eventId, drawVersion) =>
    request('POST', `/events/${encodeURIComponent(eventId)}/draws/${drawVersion}/reveal`, {
      body: { expected_draw_version: drawVersion },
    }),
  myAssignment: (eventId, _userId) =>
    request('GET', `/events/${encodeURIComponent(eventId)}/assignments/me`),
  /** Only your own recipient's wishlist, and only after the reveal. */
  recipientWishlist: (eventId) =>
    request('GET', `/events/${encodeURIComponent(eventId)}/assignments/me/wishlist`),
}
