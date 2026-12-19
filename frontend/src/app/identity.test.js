import { afterEach, describe, expect, it } from 'vitest'
import { forgetInvitation, heldCode, rememberInvitation } from './identity.js'

afterEach(() => localStorage.clear())

describe('invitation code handling', () => {
  it('keeps raw codes in memory only', () => {
    const invitation = {
      invitation_id: 'inv_memory_only',
      event_id: 'evt_test',
      code: 'raw-secret-invitation-code',
      expires_at: '2099-12-31T00:00:00Z',
    }

    rememberInvitation(invitation)

    expect(heldCode(invitation.invitation_id)).toBe(invitation.code)
    expect(localStorage.getItem('santabridge.ui.v1')).toBeNull()
    forgetInvitation(invitation.invitation_id)
    expect(heldCode(invitation.invitation_id)).toBeNull()
  })
})
