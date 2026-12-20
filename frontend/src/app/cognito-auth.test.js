import { describe, expect, it } from 'vitest'
import { safeAuthMessage } from './cognito-auth.js'

describe('Cognito email verification errors', () => {
  it('explains incorrect and expired verification codes clearly', () => {
    expect(safeAuthMessage({ name: 'CodeMismatchException' })).toMatch(/code is incorrect/i)
    expect(safeAuthMessage({ name: 'ExpiredCodeException' })).toMatch(/code has expired/i)
  })

  it('handles rate limits and email delivery failures without exposing account state', () => {
    expect(safeAuthMessage({ name: 'TooManyRequestsException' })).toMatch(/wait/i)
    expect(safeAuthMessage({ name: 'CodeDeliveryFailureException' })).toMatch(/could not deliver/i)
    expect(safeAuthMessage({ name: 'UsernameExistsException' })).toMatch(/if you already have an account/i)
    expect(safeAuthMessage({ name: 'UsernameExistsException' })).not.toMatch(/account already exists/i)
    expect(safeAuthMessage({ name: 'UserNotConfirmedException' })).toMatch(/if this email needs verification/i)
    expect(safeAuthMessage({ name: 'UserNotFoundException' })).toMatch(/if this email is registered/i)
    expect(safeAuthMessage({ name: 'UserNotFoundException' })).not.toMatch(/could not find that account/i)
  })
})
