import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

const { api, profile } = vi.hoisted(() => ({
  api: { myEvents: vi.fn() },
  profile: { userId: 'cognito-sub', name: 'Anirban' },
}))

vi.mock('../app/api.js', () => ({ api }))
vi.mock('../app/identity.js', () => ({
  activeProfile: () => profile,
  useIdentity: () => ({ profiles: [profile], activeUserId: profile.userId }),
}))

import MyEvents from './MyEvents.jsx'

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('My Events integration', () => {
  it('loads organizer and participant event memberships from the API', async () => {
    api.myEvents.mockResolvedValue([{
      event_id: 'evt_owned',
      name: 'Winter exchange',
      budget: { amount: '1500.00', currency: 'INR' },
      status: 'open',
      role: 'organizer_and_member',
      participant_status: 'active',
      active_participant_count: 3,
      join_deadline: '2099-12-31T23:59:00Z',
    }])

    render(<MemoryRouter><MyEvents /></MemoryRouter>)

    expect(await screen.findByText('Winter exchange')).toBeTruthy()
    expect(screen.getByText(/Organizer & participant/)).toBeTruthy()
    expect(api.myEvents).toHaveBeenCalledTimes(1)
  })
})
