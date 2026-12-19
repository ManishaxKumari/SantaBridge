/** Thin client for the SantaBridge FastAPI backend (/api/v1). */

const BASE = (import.meta.env.VITE_API_BASE ?? '') + '/api/v1'

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message)
    this.status = status
    this.code = code
  }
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
  return new ApiError(status, null, status >= 500 ? 'The server had a problem. Is the backend running?' : 'Request failed.')
}

async function request(method, path, { body, query } = {}) {
  const url = new URL(BASE + path, window.location.origin)
  if (query) Object.entries(query).forEach(([k, v]) => v != null && url.searchParams.set(k, v))
  let res
  try {
    res = await fetch(url, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new ApiError(0, 'network', 'Can’t reach the SantaBridge server. Start the backend on port 8000.')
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
    if (res.status >= 500 && !data) throw new ApiError(res.status, 'network', 'Can’t reach the SantaBridge server. Start the backend on port 8000.')
    throw parseError(res.status, data)
  }
  return data
}

export const api = {
  createEvent: (payload) => request('POST', '/events', { body: payload }),
  getEvent: (eventId) => request('GET', `/events/${encodeURIComponent(eventId)}`),
  join: (eventId, userId, displayName) =>
    request('POST', `/events/${encodeURIComponent(eventId)}/join`, { body: { user_id: userId, display_name: displayName } }),
  participants: (eventId) => request('GET', `/events/${encodeURIComponent(eventId)}/participants`),
  withdraw: (eventId, userId, expectedDrawVersion) =>
    request('POST', `/events/${encodeURIComponent(eventId)}/participants/me/withdraw`, {
      body: { user_id: userId, expected_draw_version: expectedDrawVersion ?? null },
    }),

  getWishlist: (eventId, userId) => request('GET', `/events/${encodeURIComponent(eventId)}/wishlist/me`, { query: { user_id: userId } }),
  saveWishlist: (eventId, userId, items) =>
    request('POST', `/events/${encodeURIComponent(eventId)}/wishlist`, { body: { user_id: userId, items } }),

  getPreferences: (eventId, userId) =>
    request('GET', `/events/${encodeURIComponent(eventId)}/participants/me/preferences`, { query: { user_id: userId } }),
  savePreferences: (eventId, userId, preferredGiverIds) =>
    request('PUT', `/events/${encodeURIComponent(eventId)}/participants/me/preferences`, {
      body: { user_id: userId, preferred_giver_ids: preferredGiverIds },
    }),
  getRestrictions: (eventId, userId) =>
    request('GET', `/events/${encodeURIComponent(eventId)}/participants/me/restrictions`, { query: { user_id: userId } }),
  saveRestrictions: (eventId, userId, forbiddenGiverIds, forbiddenRecipientIds) =>
    request('PUT', `/events/${encodeURIComponent(eventId)}/participants/me/restrictions`, {
      body: { user_id: userId, forbidden_giver_ids: forbiddenGiverIds, forbidden_recipient_ids: forbiddenRecipientIds },
    }),

  draw: (eventId, expectedDrawVersion) =>
    request('POST', `/events/${encodeURIComponent(eventId)}/draws`, { body: { expected_draw_version: expectedDrawVersion } }),
  reveal: (eventId, drawVersion) =>
    request('POST', `/events/${encodeURIComponent(eventId)}/draws/${drawVersion}/reveal`, {
      body: { expected_draw_version: drawVersion },
    }),
  myAssignment: (eventId, userId) =>
    request('GET', `/events/${encodeURIComponent(eventId)}/assignments/me`, { query: { user_id: userId } }),
}
