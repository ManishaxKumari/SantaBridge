/** Invitation links and codes. */

const PENDING_KEY = 'santabridge.pending-invite'

// The code is a secret, so it travels in the URL fragment: browsers never send
// fragments to the host, which keeps codes out of access logs and referrers.
export const invitePath = (code) => `/join#${code}`
export const inviteLink = (code) => window.location.origin + invitePath(code)

/** Links shared before invitation codes existed carried only the event ID. */
export const isLegacyInvite = (input) => /(^|\/)evt_[a-f0-9]+\/?$/i.test(input.trim())

/** Accept a bare code or a link containing one; null if neither. */
export function parseInvite(input) {
  const text = input.trim()
  if (isLegacyInvite(text)) return null
  const hash = text.lastIndexOf('#')
  const m = hash >= 0 ? text.slice(hash + 1).match(/^[\w-]{32,128}(?![\w-])/) : text.match(/^[\w-]{32,128}$/)
  return m ? m[0] : null
}

/** Hold a code for this tab while the invitee goes through Cognito sign-in. */
export const holdPendingInvite = (code) => sessionStorage.setItem(PENDING_KEY, code)

export function takePendingInvite() {
  const code = sessionStorage.getItem(PENDING_KEY)
  sessionStorage.removeItem(PENDING_KEY)
  return code
}
