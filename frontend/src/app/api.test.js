import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const { getUser } = vi.hoisted(() => ({ getUser: vi.fn() }))
vi.mock('./cognito.js', () => ({ cognitoUserManager: { getUser } }))
vi.mock('./cognito-auth.js', () => ({
  cognitoAuth: {
    fetchAuthSession: vi.fn().mockResolvedValue({
      tokens: { accessToken: { toString: () => 'test-access-token' } },
    }),
  },
}))

import { api } from './api.js'

describe('invitation API client', () => {
  beforeEach(() => {
    getUser.mockResolvedValue({ access_token: 'test-access-token' })
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      items: [{
        invitation_id: 'inv_1',
        event_id: 'evt_1',
        created_at: '2026-12-19T12:00:00Z',
        expires_at: '2026-12-26T12:00:00Z',
        status: 'active',
      }],
    }), { status: 200, headers: { 'Content-Type': 'application/json' } })))
  })

  afterEach(() => vi.unstubAllGlobals())

  it('fetches organizer invitation metadata with the Cognito access token', async () => {
    const items = await api.listInvitations('evt_1')
    const [url, options] = fetch.mock.calls[0]

    expect(new URL(url).pathname).toBe('/api/v1/events/evt_1/invitations')
    expect(options.method).toBe('GET')
    expect(options.headers.Authorization).toBe('Bearer test-access-token')
    expect(items[0]).toEqual(expect.objectContaining({
      invitation_id: 'inv_1',
      status: 'active',
    }))
    expect(items[0]).not.toHaveProperty('code')
    expect(items[0]).not.toHaveProperty('code_digest')
  })

  it('does not tell production users to start a local backend when a request fails', async () => {
    fetch.mockRejectedValueOnce(new TypeError('Failed to fetch'))

    await expect(api.myEvents()).rejects.toMatchObject({
      status: 0,
      code: 'network',
      message: 'SantaBridge could not connect. Check your connection and try again.',
    })
  })
})
